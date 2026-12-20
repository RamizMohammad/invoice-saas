import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  Outlet,
  Link,
  createRootRouteWithContext,
  useRouter,
  HeadContent,
  Scripts,
  type ErrorComponentProps,
} from "@tanstack/react-router";
import { useEffect, type ReactNode } from "react";

import appCss from "../styles.css?url";
import { Toaster } from "@/components/ui/sonner";
import { THEME_SCRIPT, useTheme } from "@/lib/theme";
import { Bear } from "@/components/bear/Bear";
import { Button, buttonClass, Logo } from "@/components/brand/ui";
import { reportLovableError } from "../lib/lovable-error-reporting";
import { UploadProvider } from "@/lib/uploads";

function NotFoundComponent() {
  return (
    <div className="flex min-h-screen flex-col px-6 py-6 md:px-12">
      <Link to="/" className="w-fit">
        <Logo />
      </Link>
      <div className="mx-auto grid w-full max-w-5xl flex-1 items-center gap-12 py-16 md:grid-cols-[1fr_15rem]">
        <div>
          <p className="tabular font-mono text-sm text-pencil">Error 404</p>
          <h1 className="mt-3 text-4xl leading-[1.05] font-semibold md:text-6xl">
            This page isn't in the pile.
          </h1>
          <p className="mt-5 max-w-[52ch] text-[17px] text-pencil">
            The link may be old, or the address has a typo. Your documents are
            safe; head back and pick up where you left off.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/" className={buttonClass("primary", "lg")}>
              Go to the home page
            </Link>
            <Link to="/documents" className={buttonClass("secondary", "lg")}>
              Open your documents
            </Link>
          </div>
        </div>
        <Bear pose="review" className="mx-auto w-48 md:w-full" />
      </div>
    </div>
  );
}

function ErrorComponent({ error, reset }: ErrorComponentProps) {
  console.error(error);
  const router = useRouter();
  useEffect(() => {
    reportLovableError(error, { boundary: "tanstack_root_error_component" });
  }, [error]);

  return (
    <div className="flex min-h-screen items-center justify-center px-6">
      <div className="sheet w-full max-w-md rounded-lg p-8">
        <Bear pose="read" className="mb-6 w-24" />
        <h1 className="text-2xl font-semibold">This page didn't load</h1>
        <p className="mt-2 text-[15px] text-pencil">
          Something failed on our side while drawing the page. Try again; if it
          keeps happening, go back to the home page.
        </p>
        <div className="mt-6 flex flex-wrap gap-2">
          <Button
            onClick={() => {
              router.invalidate();
              reset();
            }}
          >
            Try again
          </Button>
          <a href="/" className={buttonClass("secondary")}>
            Go to the home page
          </a>
        </div>
      </div>
    </div>
  );
}

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()(
  {
    head: () => ({
      // Replace these placeholders with the app's name and description when first building the app.
      // Each content route, / included, must still set its own head(). Never add og:image or
      // twitter:image here: every page without its own would inherit the root's preview image.
      meta: [
        { charSet: "utf-8" },
        { name: "viewport", content: "width=device-width, initial-scale=1" },
        { title: "Bear Docs: document extraction for Indian businesses" },
        {
          name: "description",
          content:
            "Turn GST invoices into clean, checked data. A web panel for your team, a REST API for your systems.",
        },
        { property: "og:title", content: "Bear Docs" },
        {
          property: "og:description",
          content:
            "Invoices in, clean data out. GST invoices and e-invoices, read and checked.",
        },
        { property: "og:type", content: "website" },
        { name: "theme-color", content: "#efece6" },
        { name: "twitter:card", content: "summary_large_image" },
      ],
      links: [
        {
          rel: "stylesheet",
          href: appCss,
        },
        { rel: "preconnect", href: "https://fonts.googleapis.com" },
        {
          rel: "preconnect",
          href: "https://fonts.gstatic.com",
          crossOrigin: "anonymous",
        },
        {
          rel: "stylesheet",
          href: "https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500..800&family=IBM+Plex+Mono:wght@400;500&family=Instrument+Sans:ital,wght@0,400..700;1,400&family=IBM+Plex+Sans:wght@400;500;600&display=swap",
        },
        { rel: "icon", href: "/favicon.ico", sizes: "any" },
        {
          rel: "icon",
          href: "/favicon-32.png",
          type: "image/png",
          sizes: "32x32",
        },
        { rel: "apple-touch-icon", href: "/apple-touch-icon.png" },
      ],
    }),
    shellComponent: RootShell,
    component: RootComponent,
    notFoundComponent: NotFoundComponent,
    errorComponent: ErrorComponent,
  },
);

function RootShell({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
        <HeadContent />
      </head>
      <body>
        {children}
        <Scripts />
      </body>
    </html>
  );
}

function ThemedToaster() {
  const { dark } = useTheme();
  return <Toaster theme={dark ? "dark" : "light"} position="bottom-right" />;
}

function RootComponent() {
  const { queryClient } = Route.useRouteContext();

  return (
    <QueryClientProvider client={queryClient}>
      {/* Required: nested routes render here. Removing <Outlet /> breaks all child routes. */}
      <UploadProvider>
        <Outlet />
      </UploadProvider>
      <ThemedToaster />
    </QueryClientProvider>
  );
}
