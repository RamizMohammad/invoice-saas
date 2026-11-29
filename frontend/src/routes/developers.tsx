import { createFileRoute, Link } from "@tanstack/react-router";
import { useState } from "react";
import { ArrowRight, Check, Copy, ExternalLink } from "lucide-react";
import { Bear } from "@/components/bear/Bear";
import { AppShell } from "@/components/brand/AppShell";
import {
  CodeBlock,
  GlassCard,
  GradientButton,
  PageHeader,
} from "@/components/brand/ui";
import { API_URL } from "@/lib/api";
import { humanize } from "@/lib/fields";
import { useDocTypes } from "@/lib/queries";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/developers")({
  head: () => ({ meta: [{ title: "Developers · Bear Docs" }] }),
  component: () => (
    <AppShell>
      <Developers />
    </AppShell>
  ),
});

type Lang = "curl" | "python" | "node";

const snippets = (
  base: string,
): Record<Lang, { upload: string; poll: string }> => ({
  curl: {
    upload: `curl ${base}/v1/extractions \\
  -H "X-API-Key: $BEAR_DOCS_KEY" \\
  -H "Idempotency-Key: bill-2026-1042" \\
  -F file=@invoice.pdf \\
  -F doc_type=invoice`,
    poll: `curl ${base}/v1/extractions/$ID \\
  -H "X-API-Key: $BEAR_DOCS_KEY"

# Download as Excel once it's completed
curl -o result.xlsx "${base}/v1/extractions/$ID/export?format=xlsx" \\
  -H "X-API-Key: $BEAR_DOCS_KEY"`,
  },
  python: {
    upload: `import os, httpx

bear = httpx.Client(
    base_url="${base}/v1",
    headers={"X-API-Key": os.environ["BEAR_DOCS_KEY"]},
    timeout=60,
)

with open("invoice.pdf", "rb") as f:
    doc = bear.post(
        "/extractions",
        data={"doc_type": "invoice"},
        files={"file": ("invoice.pdf", f, "application/pdf")},
        headers={"Idempotency-Key": "bill-2026-1042"},
    ).json()`,
    poll: `import time

while doc["status"] not in ("completed", "failed"):
    time.sleep(2)
    doc = bear.get(f"/extractions/{doc['id']}").json()

if doc["status"] == "failed":
    raise RuntimeError(doc["error"]["message"])

fields = doc["result"]["fields"]
total = fields["invoice.invoice_total"]["value"]
needs_review = [k for k, f in fields.items() if f["confidence"] < 0.8]`,
  },
  node: {
    upload: `import { openAsBlob } from "node:fs";

const BASE = "${base}/v1";
const headers = { "X-API-Key": process.env.BEAR_DOCS_KEY };

const form = new FormData();
form.append("file", await openAsBlob("invoice.pdf"), "invoice.pdf");
form.append("doc_type", "invoice");

let doc = await fetch(\`\${BASE}/extractions\`, {
  method: "POST",
  headers: { ...headers, "Idempotency-Key": "bill-2026-1042" },
  body: form,
}).then((r) => r.json());`,
    poll: `while (!["completed", "failed"].includes(doc.status)) {
  await new Promise((r) => setTimeout(r, 2000));
  doc = await fetch(\`\${BASE}/extractions/\${doc.id}\`, { headers })
    .then((r) => r.json());
}

if (doc.status === "failed") throw new Error(doc.error.message);
const { fields, line_items } = doc.result;
console.log(fields["invoice.invoice_total"].value, line_items.length);`,
  },
});

const ERRORS = [
  [
    "400",
    "bad_request",
    "A malformed request, e.g. an unknown field in a correction.",
  ],
  ["401", "unauthorized", "Missing, wrong or revoked API key."],
  ["402", "usage_limit_reached", "This month's document allowance is used up."],
  ["404", "not_found", "No such extraction in your account."],
  [
    "409",
    "conflict",
    "Fields changed since your revision, or the document isn't extracted yet.",
  ],
  ["413", "payload_too_large", "The file is over 30 MB."],
  ["415", "unsupported_file_type", "Not a PDF, image, Excel or CSV file."],
  [
    "422",
    "validation_error",
    "A value has the wrong type, or the form is incomplete.",
  ],
  [
    "429",
    "rate_limited",
    "Too many requests for this key; wait for Retry-After.",
  ],
  [
    "503",
    "service_unavailable",
    "We're having a moment. Retry with the same Idempotency-Key.",
  ],
];

function Copyable({ code }: { code: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="relative">
      <button
        onClick={() => {
          navigator.clipboard.writeText(code).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          });
        }}
        aria-label="Copy code"
        className="absolute right-3 top-3 z-10 grid h-8 w-8 place-items-center rounded-lg bg-white/10 text-muted-foreground transition hover:text-foreground"
      >
        {copied ? (
          <Check className="h-4 w-4 text-mint" />
        ) : (
          <Copy className="h-4 w-4" />
        )}
      </button>
      <CodeBlock code={code} />
    </div>
  );
}

function Developers() {
  const [lang, setLang] = useState<Lang>("curl");
  const types = useDocTypes();
  const [docType, setDocType] = useState("invoice");
  const code = snippets(API_URL)[lang];
  const selected = types.byName(docType);

  return (
    <>
      <PageHeader
        title="Connect your software"
        subtitle="Your accounting tool, ERP or script sends documents with an API key and gets back the same checked fields you see in the panel."
        actions={
          <a href={`${API_URL}/docs`} target="_blank" rel="noreferrer">
            <GradientButton>
              API reference <ExternalLink className="h-4 w-4" />
            </GradientButton>
          </a>
        }
      />

      <div className="grid gap-6 lg:grid-cols-[1fr_15rem]">
        <GlassCard>
          <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-muted-foreground">
            Base URL
          </p>
          <p className="mt-2 break-all font-mono text-lg text-accent">
            {API_URL}/v1
          </p>
          <p className="mt-4 text-sm text-muted-foreground">
            Send your key in the{" "}
            <code className="font-mono text-foreground">X-API-Key</code> header.
            Documents sent over the API show up in Documents and count toward
            the same monthly allowance.
          </p>
          <Link
            to="/api-keys"
            className="mt-5 inline-flex items-center gap-2 text-sm font-semibold text-gold hover:underline"
          >
            Create an API key <ArrowRight className="h-4 w-4" />
          </Link>
        </GlassCard>
        <GlassCard className="hidden items-end justify-center lg:flex">
          <Bear
            pose="review"
            say="Two calls. I counted."
            bubble="top"
            glow={false}
            className="w-40"
          />
        </GlassCard>
      </div>

      <div className="mt-10 flex items-center gap-2">
        {(["curl", "python", "node"] as const).map((l) => (
          <button
            key={l}
            onClick={() => setLang(l)}
            className={cn(
              "rounded-full px-4 py-1.5 font-mono text-sm transition",
              lang === l
                ? "bg-secondary text-secondary-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {l}
          </button>
        ))}
      </div>

      <div className="mt-6 grid gap-8 lg:grid-cols-2">
        <section>
          <h2 className="mb-1 flex items-center gap-3 text-xl font-semibold">
            <span className="grid h-7 w-7 place-items-center rounded-full bg-gold-grad text-sm font-bold text-[oklch(0.25_0.06_60)]">
              1
            </span>
            Upload
          </h2>
          <p className="mb-4 text-sm text-muted-foreground">
            Returns <span className="font-mono">202</span> with an{" "}
            <span className="font-mono">id</span>. The same file again returns
            the existing extraction with <span className="font-mono">200</span>{" "}
            and is not counted twice.
          </p>
          <Copyable code={code.upload} />
        </section>
        <section>
          <h2 className="mb-1 flex items-center gap-3 text-xl font-semibold">
            <span className="grid h-7 w-7 place-items-center rounded-full bg-gold-grad text-sm font-bold text-[oklch(0.25_0.06_60)]">
              2
            </span>
            Poll for the result
          </h2>
          <p className="mb-4 text-sm text-muted-foreground">
            <span className="font-mono">status</span> moves through queued,
            processing, then completed or failed. Most documents finish in a few
            seconds.
          </p>
          <Copyable code={code.poll} />
        </section>
      </div>

      <GlassCard className="mt-10">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-xl font-semibold">Fields by document type</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              Every field comes as{" "}
              <span className="font-mono">
                {"{ value, confidence, source }"}
              </span>
              . Missing values are <span className="font-mono">null</span>.
            </p>
          </div>
          <div className="flex rounded-full border border-white/10 bg-white/[0.04] p-1 text-sm">
            {types.items.map((t) => (
              <button
                key={t.name}
                onClick={() => setDocType(t.name)}
                className={cn(
                  "rounded-full px-4 py-1.5 font-medium transition",
                  docType === t.name
                    ? "bg-secondary text-secondary-foreground"
                    : "text-muted-foreground",
                )}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>
        <p className="mt-4 font-mono text-xs text-muted-foreground">
          doc_type = "{docType}"
        </p>
        {selected ? (
          <div className="mt-4 grid gap-6 md:grid-cols-2">
            <div>
              <p className="mb-2 font-mono text-[11px] uppercase tracking-[0.2em] text-muted-foreground">
                result.fields
              </p>
              <ul className="max-h-80 space-y-1 overflow-y-auto pr-2 font-mono text-[13px]">
                {selected.fields.map((f) => (
                  <li
                    key={f}
                    className="flex justify-between gap-4 rounded-lg px-2 py-1 hover:bg-white/5"
                  >
                    <span className="text-accent">{f}</span>
                    <span className="truncate font-sans text-muted-foreground">
                      {humanize(f)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <p className="mb-2 font-mono text-[11px] uppercase tracking-[0.2em] text-muted-foreground">
                result.line_items[] ({selected.line_items_key})
              </p>
              <ul className="space-y-1 font-mono text-[13px]">
                {selected.line_item_fields.map((f) => (
                  <li
                    key={f}
                    className="flex justify-between gap-4 rounded-lg px-2 py-1 hover:bg-white/5"
                  >
                    <span className="text-accent">{f}</span>
                    <span className="truncate font-sans text-muted-foreground">
                      {humanize(f)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        ) : (
          <p className="mt-4 text-sm text-muted-foreground">Loading fields…</p>
        )}
      </GlassCard>

      <div className="mt-10 grid gap-6 lg:grid-cols-2">
        <GlassCard>
          <h2 className="text-xl font-semibold">Good to know</h2>
          <ul className="mt-4 space-y-3 text-sm text-muted-foreground">
            <li>
              <span className="font-semibold text-foreground">
                Idempotency.
              </span>{" "}
              An <span className="font-mono">Idempotency-Key</span> replays the
              first response for 24 hours, so retries after a timeout are safe.
            </li>
            <li>
              <span className="font-semibold text-foreground">Confidence.</span>{" "}
              Scores rank fields for review; flag anything under 0.8.{" "}
              <span className="font-mono">source</span> is model, qr, checksum,
              derived or user.
            </li>
            <li>
              <span className="font-semibold text-foreground">
                Corrections.
              </span>{" "}
              <span className="font-mono">
                PATCH /v1/extractions/{"{id}"}/fields
              </span>{" "}
              with the current <span className="font-mono">revision</span>.
            </li>
            <li>
              <span className="font-semibold text-foreground">Exports.</span>{" "}
              <span className="font-mono">
                GET …/export?format=json|csv|xlsx
              </span>
              .
            </li>
            <li>
              <span className="font-semibold text-foreground">Errors</span>{" "}
              always look like{" "}
              <span className="font-mono">
                {'{"error": {"code", "message", "request_id"}}'}
              </span>
              . Quote the request id when you write to us.
            </li>
          </ul>
        </GlassCard>
        <GlassCard className="p-0">
          <h2 className="px-6 pt-6 text-xl font-semibold">
            Errors you might see
          </h2>
          <table className="mt-4 w-full text-sm">
            <tbody className="divide-y divide-white/[0.06]">
              {ERRORS.map(([status, code, meaning]) => (
                <tr key={code}>
                  <td className="whitespace-nowrap px-6 py-2.5 font-mono text-gold">
                    {status}
                  </td>
                  <td className="px-2 py-2.5 font-mono text-xs text-accent">
                    {code}
                  </td>
                  <td className="px-6 py-2.5 text-muted-foreground">
                    {meaning}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </GlassCard>
      </div>
    </>
  );
}
