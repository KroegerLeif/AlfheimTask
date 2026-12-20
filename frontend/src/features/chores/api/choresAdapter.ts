import { unwrapApiResponse, type AlfheimApiClient } from "@/shared/api/client";
import type { components } from "@/shared/api/generated/schema";

export type Chore = components["schemas"]["ChoreResponse"];
export type ChoreList = components["schemas"]["ChoreListResponse"];
export type ChoreCreate = components["schemas"]["ChoreCreateRequest"];
export type ChoreUpdate = components["schemas"]["ChoreUpdateRequest"];
export type ChoreComplete = components["schemas"]["ChoreCompleteRequest"];
export type ChoreCompleteResult = components["schemas"]["ChoreCompleteResponse"];
export type ChoreCompletion = components["schemas"]["ChoreCompletionResponse"];
export type ChorePriority = components["schemas"]["ChorePriority"];
export type ChoreStatus = components["schemas"]["ChoreStatus"];
export type RecurrenceRule = components["schemas"]["RecurrenceRuleResponse"];
export type RecurrenceRuleInput = components["schemas"]["RecurrenceRuleInput"];
export type RecurrenceType = components["schemas"]["RecurrenceType"];
export type RecurrenceAnchor = components["schemas"]["RecurrenceAnchor"];

export interface ListChoresParams {
  status?: ChoreStatus;
  assignee?: string;
  priority?: ChorePriority;
  include_archived?: boolean;
  limit?: number;
  offset?: number;
}

export async function listChores(
  client: AlfheimApiClient,
  params: ListChoresParams = {},
): Promise<ChoreList> {
  return unwrapApiResponse(
    client.GET("/api/chores", {
      params: {
        query: {
          limit: params.limit ?? 100,
          offset: params.offset ?? 0,
          include_archived: params.include_archived ?? false,
          ...(params.status ? { status: params.status } : {}),
          ...(params.assignee ? { assignee: params.assignee } : {}),
          ...(params.priority ? { priority: params.priority } : {}),
        },
      },
    }),
  );
}

export async function createChore(
  client: AlfheimApiClient,
  body: ChoreCreate,
): Promise<Chore> {
  return unwrapApiResponse(
    client.POST("/api/chores", {
      body,
    }),
  );
}

export async function updateChore(
  client: AlfheimApiClient,
  choreId: string,
  body: ChoreUpdate,
): Promise<Chore> {
  return unwrapApiResponse(
    client.PATCH("/api/chores/{chore_id}", {
      params: { path: { chore_id: choreId } },
      body,
    }),
  );
}

export async function completeChore(
  client: AlfheimApiClient,
  choreId: string,
  body?: ChoreComplete,
): Promise<ChoreCompleteResult> {
  return unwrapApiResponse(
    client.POST("/api/chores/{chore_id}/complete", {
      params: { path: { chore_id: choreId } },
      ...(body ? { body } : {}),
    }),
  );
}

export async function reopenChore(
  client: AlfheimApiClient,
  choreId: string,
): Promise<Chore> {
  return unwrapApiResponse(
    client.POST("/api/chores/{chore_id}/reopen", {
      params: { path: { chore_id: choreId } },
    }),
  );
}

export async function archiveChore(
  client: AlfheimApiClient,
  choreId: string,
): Promise<Chore> {
  return unwrapApiResponse(
    client.DELETE("/api/chores/{chore_id}", {
      params: { path: { chore_id: choreId } },
    }),
  );
}
