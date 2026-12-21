import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import App from "../src/App";
import { request } from "../src/api";

vi.mock("../src/api", async (importOriginal) => ({
  ...(await importOriginal()),
  request: vi.fn(),
}));

const assessment = {
  recommendation: "ESCALATE",
  rule_id: "P3",
  reason: "Denied transfer",
  evidence_ids: ["DEMO-B-E04"],
};
const replay = {
  case_id: "DEMO-B",
  minute: 12,
  cutoff: "2026-01-01T09:12:00Z",
  policy: assessment,
  visible_events: [
    {
      event_id: "DEMO-B-E04",
      source: "storage",
      observed_at: "2026-01-01T09:12:00Z",
      details: { downloaded_files: 127 },
    },
  ],
};
const run = {
  ...replay,
  run_id: "RUN-123",
  created_at: replay.cutoff,
  policy_assessment: assessment,
  proposed_recommendation: "ESCALATE",
  trace: [],
  report: {
    mode: "local",
    short_summary: "Denied transfer",
    evidence_refs: assessment.evidence_ids,
    unresolved_questions: [],
  },
};

beforeEach(() => {
  vi.stubGlobal("scrollTo", vi.fn());
  HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute("open", "");
  };
  request.mockImplementation(async (path, body) => {
    switch (path) {
      case "/health":
        return {
          default_planner_mode: "local",
          default_retrieval_backend: "keyword",
        };
      case "/cases":
        return [{ case_id: "DEMO-B", title: "Example" }];
      case "/cases/DEMO-B/replay?minute=12":
        return replay;
      case "/cases/DEMO-B/replay?minute=2":
        return {
          ...replay,
          minute: 2,
          cutoff: "2026-01-01T09:02:00Z",
          visible_events: [],
          policy: { ...assessment, recommendation: "WAIT", evidence_ids: [] },
        };
      case "/investigations":
        return body ? run : [run];
      case "/investigations/RUN-123":
        return run;
      case "/investigations/RUN-123/review":
        return {
          ...run,
          human_decision: {
            ...body,
            is_override: true,
            reviewed_at: run.created_at,
          },
        };
      default:
        throw Error(path);
    }
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

it("removes stale evidence and review controls on seek, then restores the archived cutoff", async () => {
  render(<App />);
  await screen.findByText("File download activity");
  fireEvent.click(screen.getByText("Run investigation"));
  await screen.findByText("Review decision");
  fireEvent.click(screen.getByText("2m"));
  await screen.findByText("Wait");
  expect(screen.queryByText("Review decision")).toBeNull();
  expect(screen.queryByText("File download activity")).toBeNull();
  fireEvent.click(screen.getByText("Review history"));
  fireEvent.click(await screen.findByText("RUN-123"));
  await screen.findByText("Review decision");
  expect(screen.getByRole("slider").value).toBe("12");
  expect(screen.getByText("File download activity")).toBeTruthy();
  expect(
    request.mock.calls.filter(
      ([path, body]) => path === "/investigations" && body,
    ),
  ).toHaveLength(1);
});

it("requires a reason for an override and sends it to the displayed investigation", async () => {
  render(<App />);
  await screen.findByText("File download activity");
  fireEvent.click(screen.getByText("Run investigation"));
  fireEvent.click(await screen.findByText("Review decision"));
  fireEvent.change(screen.getByLabelText("Decision"), {
    target: { value: "WAIT" },
  });
  const button = screen.getByText("Submit decision");
  expect(button.disabled).toBe(true);
  fireEvent.change(screen.getByRole("textbox"), {
    target: { value: "Verify authorization" },
  });
  fireEvent.click(button);
  await screen.findByText("Review complete");
  expect(request).toHaveBeenCalledWith("/investigations/RUN-123/review", {
    decision: "WAIT",
    note: "Verify authorization",
  });
  expect(screen.queryByText("Review decision")).toBeNull();
});
