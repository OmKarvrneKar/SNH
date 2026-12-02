import { afterEach, describe, expect, it, vi } from "vitest";
import {
  formatDateTime,
  formatShortDate,
  formatValidityWindow,
} from "./components/StatusBadges";
import { ApiError, memoryApi } from "./services/api";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("StatusBadges date and validity formatting", () => {
  it("formats ISO dates and unknown bounds deterministically", () => {
    expect(formatShortDate(null)).toBe("Unknown");
    expect(formatShortDate("2026-11-28T00:00:00Z")).toBe("2026-11-28");
    expect(formatDateTime("2026-11-28T12:30:00")).toBe("2026-11-28 12:30 UTC");
    expect(formatValidityWindow(null, null, "UNKNOWN")).toBe(
      "Unknown dates (ongoing)"
    );
    expect(
      formatValidityWindow("2024-01-01T00:00:00Z", "2025-01-01T00:00:00Z")
    ).toBe("2024-01-01 → 2025-01-01");
  });
});

describe("memoryApi client", () => {
  it("serializes conflict filters using resolution_state and parses JSON", async () => {
    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => [],
    });
    vi.stubGlobal("fetch", mockFetch);

    await memoryApi.listConflicts({ resolution_state: "OPEN" });
    expect(mockFetch).toHaveBeenCalledTimes(1);
    const [url] = mockFetch.mock.calls[0];
    expect(String(url)).toContain("/conflicts?resolution_state=OPEN");
  });

  it("throws ApiError with parsed backend detail on HTTP error", async () => {
    const mockFetch = vi.fn().mockResolvedValue({
      ok: false,
      status: 409,
      json: async () => ({ detail: "Conflict already resolved" }),
    });
    vi.stubGlobal("fetch", mockFetch);

    await expect(
      memoryApi.resolveConflict("cid-1", {
        action: "REJECT_INCOMING",
        explanation: "Duplicate test",
      })
    ).rejects.toMatchObject({
      name: "ApiError",
      status: 409,
      detail: "Conflict already resolved",
    } satisfies Partial<ApiError>);
  });
});

