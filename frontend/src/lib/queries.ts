import { useQuery } from "@tanstack/react-query";
import { api, slugOf, type DocTypeInfo, type DocTypePath } from "@/lib/api";
import { DOC_TYPES_FALLBACK } from "@/lib/fields";

/** GET /api/doc-types, cached for the session. */
export function useDocTypes() {
  const q = useQuery({
    queryKey: ["doc-types"],
    queryFn: api.docTypes,
    staleTime: Infinity,
  });
  const items: Pick<DocTypeInfo, "name" | "label" | "path">[] =
    q.data?.items ?? DOC_TYPES_FALLBACK;
  const bySlug = (slug: DocTypePath) =>
    q.data?.items.find((t) => slugOf(t) === slug);
  const byName = (name: string) => q.data?.items.find((t) => t.name === name);
  return { ...q, items, bySlug, byName };
}

export function useTemplates(docType?: string) {
  return useQuery({
    queryKey: ["templates", docType ?? "all"],
    queryFn: () => api.templates.list(docType),
  });
}
