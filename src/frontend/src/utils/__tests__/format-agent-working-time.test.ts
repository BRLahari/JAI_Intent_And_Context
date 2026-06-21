import { formatAgentWorkingTime } from "../format-agent-working-time";

describe("formatAgentWorkingTime", () => {
  it("returns zero time for null", () => {
    expect(formatAgentWorkingTime(null)).toBe("0H:00M");
  });

  it("returns zero time for undefined", () => {
    expect(formatAgentWorkingTime(undefined)).toBe("0H:00M");
  });

  it("returns zero time for zero milliseconds", () => {
    expect(formatAgentWorkingTime(0)).toBe("0H:00M");
  });

  it("formats one minute", () => {
    expect(formatAgentWorkingTime(60_000)).toBe("0H:01M");
  });

  it("formats ninety minutes", () => {
    expect(formatAgentWorkingTime(90 * 60_000)).toBe("1H:30M");
  });

  it("formats six and a half hours", () => {
    expect(formatAgentWorkingTime((6 * 60 + 30) * 60_000)).toBe("6H:30M");
  });

  it("allows hours to exceed twenty-four", () => {
    expect(formatAgentWorkingTime(25 * 60 * 60_000)).toBe("25H:00M");
  });

  it("returns zero time for negative and NaN values", () => {
    expect(formatAgentWorkingTime(-1)).toBe("0H:00M");
    expect(formatAgentWorkingTime(Number.NaN)).toBe("0H:00M");
  });

  it("floors to whole minutes", () => {
    expect(formatAgentWorkingTime(119_999)).toBe("0H:01M");
  });
});
