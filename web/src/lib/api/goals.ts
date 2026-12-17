/** Every talk's goal, for the Goals hub. */
import { apiRequest } from "./client";
import type { GoalList } from "./types";

export function listGoals(): Promise<GoalList> {
  return apiRequest<GoalList>("/goals");
}
