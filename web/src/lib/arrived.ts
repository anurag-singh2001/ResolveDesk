import { ApiError } from "../api/client";
import type { CheckResult } from "./useAction";

/** For a `check` that asks the server about one request key: found is done, 404 is not done, and
 * anything else says nothing, so the action stays unknown. */
export async function arrived<T>(read: Promise<T>): Promise<CheckResult<T>> {
  try {
    return { outcome: "done", result: await read };
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return { outcome: "not_done" };
    throw err;
  }
}
