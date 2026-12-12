import { createFileRoute, Link } from "@tanstack/react-router";
import { useState } from "react";
import { Check, Copy, ExternalLink } from "lucide-react";
import { AppShell } from "@/components/brand/AppShell";
import { buttonClass, CodeBlock, PageHeader } from "@/components/brand/ui";
import { API_URL } from "@/lib/api";
import { fieldLabel, humanize } from "@/lib/fields";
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
  headers,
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
  ["413", "payload_too_large", "The file is over 30 MB or 100 pages."],
  [
    "415",
    "unsupported_file_type",
    "Not a PDF or an image (JPG, PNG, WebP, TIFF).",
  ],
  [
    "422",
    "validation_error",
    "A value has the wrong type, or the form is incomplete.",
  ],
  [
    "429",
    "rate_limited",
    "Over 120 requests a minute on this key. Wait and retry.",
  ],
  [
    "503",
    "service_unavailable",
    "A temporary problem on our side. Retry; a repeat upload isn't charged twice.",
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
        className="absolute right-3 top-3 z-10 inline-flex h-7 items-center gap-1.5 rounded-md border border-white/10 bg-white/5 px-2 text-[12px] text-[#e9e1ec]/80 transition-colors hover:bg-white/10 hover:text-white"
      >
        {copied ? (
          <Check className="h-3.5 w-3.5" />
        ) : (
          <Copy className="h-3.5 w-3.5" />
        )}
        {copied ? "Copied" : "Copy"}
      </button>
      <CodeBlock code={code} />
    </div>
  );
}

const Mono = ({ children }: { children: React.ReactNode }) => (
  <code className="rounded-[3px] bg-ink/[0.05] px-1 py-px font-mono text-[0.92em] text-ink">
    {children}
  </code>
);

function Developers() {
  const [lang, setLang] = useState<Lang>("curl");
  const types = useDocTypes();
  const code = snippets(API_URL)[lang];
  const invoice = types.byName("invoice");

  return (
    <>
      <PageHeader
        title="Connect your software"
        subtitle="Your accounting tool, ERP or script sends invoices with an API key and gets back the same checked values you see here."
        actions={
          <>
            <Link to="/api-keys" className={buttonClass("secondary")}>
              Create an API key
            </Link>
            <a
              href={`${API_URL}/docs`}
              target="_blank"
              rel="noreferrer"
              className={buttonClass("primary")}
            >
              API reference <ExternalLink />
            </a>
          </>
        }
      />

      <dl className="sheet grid rounded-[10px] md:grid-cols-3 md:divide-x md:divide-rule max-md:divide-y max-md:divide-rule">
        {[
          [
            "Base URL",
            <span className="break-all font-mono text-[13.5px]">
              {API_URL}/v1
            </span>,
          ],
          [
            "Authentication",
            <>
              Your key in the <Mono>X-API-Key</Mono> header
            </>,
          ],
          [
            "Limits",
            "30 MB and 100 pages a file. 120 requests a minute per key.",
          ],
        ].map(([k, v]) => (
          <div key={String(k)} className="px-6 py-4">
            <dt className="text-[12.5px] text-pencil">{k}</dt>
            <dd className="mt-1 text-[14px] text-ink">{v}</dd>
          </div>
        ))}
      </dl>

      <div className="mt-10 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-[17px] font-semibold">Two calls</h2>
          <p className="mt-0.5 text-[13px] text-pencil">
            Upload the file, then ask for the result until it's ready.
          </p>
        </div>
        <div
          className="inline-flex rounded-md border border-rule-strong bg-sheet p-0.5 text-[13px]"
          role="tablist"
          aria-label="Language"
        >
          {(["curl", "python", "node"] as const).map((l) => (
            <button
              key={l}
              role="tab"
              aria-selected={lang === l}
              onClick={() => setLang(l)}
              className={cn(
                "rounded-[4px] px-3 py-1.5 font-medium transition-colors",
                lang === l
                  ? "bg-ink text-ledger"
                  : "text-pencil hover:text-ink",
              )}
            >
              {l === "curl" ? "curl" : l === "python" ? "Python" : "Node"}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-4 grid grid-cols-1 gap-6 lg:grid-cols-2 [&>*]:min-w-0">
        <section>
          <h3 className="text-[14px] font-semibold">1. Upload</h3>
          <p className="mb-3 mt-1 text-[13px] leading-snug text-pencil">
            Answers <Mono>202</Mono> with an <Mono>id</Mono>. Upload the same
            file again and you get the existing extraction with <Mono>200</Mono>
            , and it isn't counted twice.
          </p>
          <Copyable code={code.upload} />
        </section>
        <section>
          <h3 className="text-[14px] font-semibold">2. Fetch the result</h3>
          <p className="mb-3 mt-1 text-[13px] leading-snug text-pencil">
            <Mono>status</Mono> goes from queued to processing, then completed
            or failed. Most invoices are done within seconds.
          </p>
          <Copyable code={code.poll} />
        </section>
      </div>

      <div className="mt-12 grid grid-cols-1 gap-8 xl:grid-cols-2 [&>*]:min-w-0">
        <section>
          <h2 className="text-[17px] font-semibold">What comes back</h2>
          <p className="mt-0.5 text-[13px] text-pencil">
            Each value arrives as <Mono>{"{ value, confidence, source }"}</Mono>
            . A value that isn't on the invoice is <Mono>null</Mono>.
          </p>
          {invoice ? (
            <div className="sheet mt-4 overflow-hidden rounded-[10px]">
              <div className="max-h-[26rem] overflow-y-auto">
                <table className="w-full text-[13px]">
                  <thead className="sticky top-0 bg-sheet">
                    <tr className="border-b border-rule text-left text-[12px] text-pencil">
                      <th className="px-5 py-2.5 font-medium">Key</th>
                      <th className="px-5 py-2.5 font-medium">Meaning</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-rule">
                    {invoice.fields.map((f) => (
                      <tr key={f}>
                        <td className="px-5 py-2 font-mono text-[12.5px] text-plum-deep">
                          {f}
                        </td>
                        <td className="px-5 py-2 text-pencil">
                          {fieldLabel(f)}
                        </td>
                      </tr>
                    ))}
                    <tr className="bg-ledger/60">
                      <td
                        colSpan={2}
                        className="px-5 py-2 text-[12px] font-medium text-pencil"
                      >
                        Each row of{" "}
                        <span className="font-mono">result.line_items</span>
                      </td>
                    </tr>
                    {invoice.line_item_fields.map((f) => (
                      <tr key={`li-${f}`}>
                        <td className="px-5 py-2 font-mono text-[12.5px] text-plum-deep">
                          {f}
                        </td>
                        <td className="px-5 py-2 text-pencil">{humanize(f)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : (
            <div className="mt-4 h-64 animate-pulse rounded-[10px] bg-sheet" />
          )}
        </section>

        <div className="space-y-10">
          <section>
            <h2 className="text-[17px] font-semibold">Good to know</h2>
            <dl className="mt-3 space-y-4 text-[13.5px] leading-snug">
              {[
                [
                  "Confidence",
                  <>
                    Use it to decide what a person should look at. We flag
                    anything under <Mono>0.8</Mono>. <Mono>source</Mono> says
                    where a value came from: model, qr, checksum, derived or
                    user.
                  </>,
                ],
                [
                  "Corrections",
                  <>
                    <Mono>PATCH /v1/extractions/{"{id}"}/fields</Mono> with the{" "}
                    <Mono>revision</Mono> you last read. A stale revision
                    answers <Mono>409</Mono>.
                  </>,
                ],
                [
                  "Exports",
                  <>
                    <Mono>GET /v1/extractions/{"{id}"}/export?format=xlsx</Mono>
                    , or <Mono>csv</Mono> or <Mono>json</Mono>.
                  </>,
                ],
                [
                  "Errors",
                  <>
                    Always{" "}
                    <Mono>
                      {'{"error": {"code", "message", "request_id"}}'}
                    </Mono>
                    . Quote the request id when you write to us.
                  </>,
                ],
              ].map(([k, v]) => (
                <div
                  key={String(k)}
                  className="grid gap-1 sm:grid-cols-[7.5rem_minmax(0,1fr)]"
                >
                  <dt className="font-medium text-ink">{k}</dt>
                  <dd className="text-pencil">{v}</dd>
                </div>
              ))}
            </dl>
          </section>

          <section>
            <h2 className="text-[17px] font-semibold">Errors you might see</h2>
            <div className="sheet mt-4 overflow-hidden rounded-[10px]">
              <table className="w-full text-[13px]">
                <tbody className="divide-y divide-rule">
                  {ERRORS.map(([status, code, meaning]) => (
                    <tr key={code}>
                      <td className="tabular whitespace-nowrap py-2.5 pl-5 pr-2 align-top font-mono text-ink">
                        {status}
                      </td>
                      <td className="hidden px-3 py-2.5 align-top font-mono text-[12px] text-plum-deep sm:table-cell">
                        {code}
                      </td>
                      <td className="py-2.5 pl-3 pr-5 text-pencil">
                        {meaning}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      </div>
    </>
  );
}
