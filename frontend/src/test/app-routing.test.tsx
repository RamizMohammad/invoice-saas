import { QueryClient } from "@tanstack/react-query";
import { createRouter, rootRouteId } from "@tanstack/react-router";
import { describe, expect, it } from "vitest";

import { routeTree } from "@/routeTree.gen";

// Match routes without running loaders or rendering: loaders may need a server or
// network the test run lacks, and jsdom never loads the stylesheets React waits on.
describe("App routing", () => {
  const router = createRouter({
    routeTree,
    context: { queryClient: new QueryClient() },
  });

  it.each([
    ["/", "/"],
    ["/login", "/login"],
    ["/dashboard", "/dashboard"],
    ["/extract", "/extract"],
    ["/documents", "/documents/"],
    ["/documents/doc_123", "/documents/$id"],
    ["/developers", "/developers"],
    ["/api-keys", "/api-keys"],
    ["/team", "/team"],
    ["/billing", "/billing"],
  ])("matches %s", (path, routeId) => {
    expect(router.matchRoutes(path).at(-1)?.routeId).toBe(routeId);
  });

  it("falls back to not found for unknown pages", () => {
    expect(router.matchRoutes("/no-such-page").at(-1)?.routeId).toBe(
      rootRouteId,
    );
  });
});
