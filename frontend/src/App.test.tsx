import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import {
  GanttChart,
  classifyAssignmentChange,
} from "./components/GanttChart";
import { extractApiErrorMessage, type ProductionSchedule } from "./api";
import { toUtcIso } from "./App";

const sampleSchedule: ProductionSchedule = {
  schedule_id: "SCHEDULE-OPT-TEST",
  total_delay_minutes: 0,
  assignments: [
    {
      operation_id: "OP1",
      order_id: "ORD1",
      machine_id: "M1",
      start_time: "2026-12-12T08:00:00Z",
      end_time: "2026-12-12T08:30:00Z",
    },
    {
      operation_id: "OP2",
      order_id: "ORD1",
      machine_id: "M2",
      start_time: "2026-12-12T08:30:00Z",
      end_time: "2026-12-12T09:00:00Z",
    },
    {
      operation_id: "OP3",
      order_id: "ORD2",
      machine_id: "M3",
      start_time: "2026-12-12T08:00:00Z",
      end_time: "2026-12-12T08:20:00Z",
    },
  ],
};

describe("GanttChart", () => {
  it("renders empty state when schedule is null", () => {
    const html = renderToStaticMarkup(<GanttChart schedule={null} />);
    expect(html).toContain("Aucun planning généré");
  });

  it("renders machine rows, legend and operation bars from real schedule data", () => {
    const html = renderToStaticMarkup(<GanttChart schedule={sampleSchedule} />);
    expect(html).toContain("SCHEDULE-OPT-TEST");
    expect(html).toContain("Inchangée");
    expect(html).toContain("Horaire modifié");
    expect(html).toContain("Machine réaffectée");
    expect(html).toContain("M1");
    expect(html).toContain("OP1");
    expect(html).toContain("30m");
  });

  it("distinguishes unchanged, time-shifted, and reassigned operations with normalized dates", () => {
    const replanned: ProductionSchedule = {
      schedule_id: "SCHEDULE-REPLAN-TEST",
      total_delay_minutes: 10,
      assignments: [
        // OP1: reassigned M1 -> M2
        { ...sampleSchedule.assignments[0], machine_id: "M2" },
        // OP2: time shifted only on same machine M2
        {
          ...sampleSchedule.assignments[1],
          start_time: "2026-12-12T08:40:00Z",
          end_time: "2026-12-12T09:10:00Z",
        },
        // OP3: identical instant formatted with +00:00 instead of Z
        {
          ...sampleSchedule.assignments[2],
          start_time: "2026-12-12T08:00:00+00:00",
          end_time: "2026-12-12T08:20:00+00:00",
        },
      ],
    };

    expect(
      classifyAssignmentChange(
        replanned.assignments[0],
        sampleSchedule.assignments[0],
      ),
    ).toBe("reassigned");
    expect(
      classifyAssignmentChange(
        replanned.assignments[1],
        sampleSchedule.assignments[1],
      ),
    ).toBe("time-shifted");
    expect(
      classifyAssignmentChange(
        replanned.assignments[2],
        sampleSchedule.assignments[2],
      ),
    ).toBe("unchanged");

    const html = renderToStaticMarkup(
      <GanttChart schedule={replanned} previousSchedule={sampleSchedule} />,
    );
    expect(html).toContain("gantt-bar reassigned");
    expect(html).toContain("gantt-bar time-shifted");
    expect(html).toContain("gantt-bar unchanged");
  });
});

describe("API error formatting and UTC date conversion", () => {
  it("formats FastAPI string and array validation errors cleanly", () => {
    expect(extractApiErrorMessage(409, { detail: "Planning infaisable" })).toBe(
      "Planning infaisable",
    );
    expect(
      extractApiErrorMessage(422, {
        detail: [
          {
            loc: ["body", "now"],
            msg: "Input should be a valid datetime",
          },
        ],
      }),
    ).toContain("now");
    expect(extractApiErrorMessage(500, { detail: "secret trace" })).not.toContain(
      "secret trace",
    );
  });

  it("validates and converts datetime-local values to UTC ISO", () => {
    expect(toUtcIso("2026-12-25T08:30")).toBe("2026-12-25T08:30:00Z");
    expect(toUtcIso("invalid")).toBeNull();
    expect(toUtcIso("")).toBeNull();
  });
});
