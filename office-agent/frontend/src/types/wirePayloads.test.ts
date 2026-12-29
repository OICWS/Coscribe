import { expectTypeOf, it } from "vitest";
import type {
  QuestionOption, QuestionSpec, WorkflowAddedSteps, WorkflowAgentActivity,
  WorkflowAskChoice, WorkflowAskField,
} from "./wire";

it("keeps publicly exported nested payload types the same after generation", () => {
  expectTypeOf<QuestionSpec["options"][number]>().toEqualTypeOf<QuestionOption>();
  expectTypeOf<NonNullable<WorkflowAgentActivity["added"]>>().toEqualTypeOf<WorkflowAddedSteps>();
  expectTypeOf<NonNullable<WorkflowAskField["items"]>[number]>().toEqualTypeOf<WorkflowAskChoice>();
});
