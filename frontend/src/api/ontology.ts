import { useQuery } from "@tanstack/react-query";
import type { OntologyNode, OntologyNodeDetail, OntologySchema } from "./api.types.ts";
import { apiRequest } from "./client.ts";

// GET /ontology - the node and edge types with their counts
export function useOntology() {
  return useQuery({
    queryKey: ["ontology", "schema"],
    queryFn: async ({ signal }) => (await apiRequest<OntologySchema>("/ontology", { signal })).data,
  });
}

// GET /ontology/nodes?type=&q= - up to 50 nodes; a null type searches every type
export function useOntologyNodes(type: string | null, q: string) {
  return useQuery({
    queryKey: ["ontology", "nodes", type, q],
    queryFn: async ({ signal }) => {
      const params = new URLSearchParams({ ...(type === null ? {} : { type }), q });
      return (await apiRequest<OntologyNode[]>(`/ontology/nodes?${params}`, { signal })).data;
    },
  });
}

// GET /ontology/nodes/{id} - a node with its neighbours; idle while id is null
export function useOntologyNode(id: number | null) {
  return useQuery({
    queryKey: ["ontology", "node", id],
    enabled: id !== null,
    queryFn: async ({ signal }) => (await apiRequest<OntologyNodeDetail>(`/ontology/nodes/${id}`, { signal })).data,
  });
}
