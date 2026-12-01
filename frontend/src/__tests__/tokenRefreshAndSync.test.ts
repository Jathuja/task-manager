import { vi } from "vitest";
import {
  clearAccessToken,
  getAccessToken,
  refreshAccessTokenSingleFlight,
  refreshClient,
  setAccessToken,
} from "../api/client";
import { formatLocalDateISO, isDateOnlyOverdue, parseLocalDateOnly } from "../utils/date";

describe("Token & date utilities", () => {
  afterEach(() => {
    clearAccessToken();
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  test("stores access token only in memory, never in localStorage or sessionStorage", () => {
    setAccessToken("mem-jwt-token");
    expect(getAccessToken()).toBe("mem-jwt-token");
    expect(window.localStorage.getItem("token")).toBeNull();
    expect(window.sessionStorage.getItem("token")).toBeNull();
    clearAccessToken();
    expect(getAccessToken()).toBeNull();
  });

  test("single-flight refresh deduplicates concurrent refresh calls", async () => {
    const postSpy = vi.spyOn(refreshClient, "post").mockResolvedValue({
      data: { access_token: "fresh-access-123", token_type: "bearer" },
    });

    const [t1, t2, t3] = await Promise.all([
      refreshAccessTokenSingleFlight({ silentOnUnauthorized: true }),
      refreshAccessTokenSingleFlight({ silentOnUnauthorized: true }),
      refreshAccessTokenSingleFlight({ silentOnUnauthorized: true }),
    ]);

    expect(postSpy).toHaveBeenCalledTimes(1);
    expect(t1).toBe("fresh-access-123");
    expect(t2).toBe("fresh-access-123");
    expect(t3).toBe("fresh-access-123");
    expect(getAccessToken()).toBe("fresh-access-123");
  });

  test("parseLocalDateOnly avoids UTC day-shift and evaluates overdue state accurately", () => {
    const parsed = parseLocalDateOnly("2026-12-01");
    expect(parsed).not.toBeNull();
    expect(parsed!.getFullYear()).toBe(2026);
    expect(parsed!.getMonth()).toBe(11);
    expect(parsed!.getDate()).toBe(1);
    expect(formatLocalDateISO(parsed!)).toBe("2026-12-01");

    expect(isDateOnlyOverdue("2000-01-01", "todo")).toBe(true);
    expect(isDateOnlyOverdue("2000-01-01", "done")).toBe(false);
    expect(isDateOnlyOverdue("2099-12-31", "todo")).toBe(false);
  });
});
