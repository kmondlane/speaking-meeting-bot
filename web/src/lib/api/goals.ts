/** Every talk's goal, for the Goals hub, and the goals Diadi proposes. */
import { apiRequest } from "./client";
import type { GoalList, GoalProposal } from "./types";

export function listGoals(): Promise<GoalList> {
  return apiRequest<GoalList>("/goals");
}

/** Keep a proposed goal, in its own words or yours. */
export function acceptGoalProposal(proposal: GoalProposal, goal: string): Promise<void> {
  return apiRequest<void>(`/goals/proposals/${encodeURIComponent(proposal.id)}/accept`, {
    method: "POST",
    body: { partner_id: proposal.partner_id, goal },
  });
}

/** Put a proposed goal away for good. */
export function dismissGoalProposal(proposal: GoalProposal): Promise<void> {
  return apiRequest<void>(`/goals/proposals/${encodeURIComponent(proposal.id)}/dismiss`, {
    method: "POST",
    body: { partner_id: proposal.partner_id },
  });
}

/** Stop keeping a goal you accepted. */
export function removeSavedGoal(goalId: string): Promise<void> {
  return apiRequest<void>(`/goals/saved/${encodeURIComponent(goalId)}`, { method: "DELETE" });
}
