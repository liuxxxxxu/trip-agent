# Travel Report Recommendation Detail Design

## Purpose

Fix three report-quality problems without changing the protocol schema:

- when preference tags are empty, `overview.preference_fit` must use a neutral Chinese summary instead of a negative or placeholder sentence;
- hotel recommendations should target six visible items and carry concrete detail fields;
- attraction recommendations should include a specific location note and a clear reason.

The implementation must stay within the existing `PlanReport`, `AccommodationOption`, and `Recommendation` fields.

## Goals

- Keep user-facing preference text neutral when no preferences are provided.
- Make hotel output consistently aim for six recommendations when the source evidence allows it.
- Ensure hotel cards display concrete information using the current fields:
  - `name`
  - `location_note`
  - `price_summary`
  - `room_summary`
  - `cancellation_note`
  - `reason`
- Ensure attraction cards show both `location_note` and `reason`.
- Add lightweight post-processing that removes placeholder phrasing and normalizes list size.

## Non-Goals

- Adding new schema fields.
- Rebuilding the hotel or attraction retrieval pipeline.
- Introducing a separate hotel ranking model.
- Changing the desktop report layout beyond what is needed to surface the existing fields.
- Inventing hotel facts when the runtime does not have supporting evidence.

## Current Problem

The current agent/runtime path can produce:

- an empty-preference summary such as `No specific preferences; general leisure trip`;
- too few hotel items, or hotel items that do not surface enough visible detail;
- attraction recommendations that are too generic and omit place-specific context.

The codebase already has the needed fields. The issue is generation discipline plus final cleanup.

## Recommended Design

Use two layers:

1. tighten the generation instructions in the agent prompt/user message;
2. add a small post-processing step after `PlanReport` extraction/validation.

```text
PlanRequest
  -> agent prompt with stronger content rules
  -> agent returns PlanReport-shaped JSON
  -> runtime validates PlanReport
  -> lightweight normalization pass
  -> desktop renders existing fields
```

## Generation Rules

### Preference summary

When `preference_tags` is empty, the agent must not mention missing preferences. It should write a neutral travel summary such as:

`按常规休闲节奏安排行程，兼顾交通便利与游览舒适度`

Rules:

- no English placeholder text;
- no sentence that explains the user has no preferences;
- no self-referential wording about missing preference data.

When preferences exist, the summary may remain tailored, but it must still read like a travel recommendation, not a data dump.

### Hotels

The agent should target six accommodation items whenever the hotel source can support it.

Rules:

- prefer six items in the final report;
- preserve all concrete hotel fields from evidence;
- do not leave hotel cards as name-only items when detail fields are available;
- use `location_note` to show the hotel area or nearby landmark;
- use `reason` to explain why the hotel fits the trip;
- do not fabricate price, room, or cancellation text.

If the source evidence is insufficient for six concrete hotels, the runtime must keep the honest available items and avoid inventing the missing ones.

### Attractions

Each attraction should include:

- a concrete location hint in `location_note`;
- a short recommendation reason in `reason`.

The agent should avoid vague attraction names or generic one-line summaries that do not help the user place the spot on a map.

## Lightweight Post-Processing

Add a small normalization pass in the sidecar after `PlanReport` extraction and validation.

Responsibilities:

- replace placeholder preference summaries with the neutral default when `preference_tags` is empty and the output text is empty or clearly placeholder-like;
- trim hotel recommendations to the first six visible items;
- keep the hotel list order stable;
- strip known placeholder phrases from hotel or attraction text fields when they leak through;
- leave evidence-backed details untouched;
- never invent missing hotel or attraction facts.

This pass should be narrow and deterministic. It is not a second ranking engine.

## Implementation Surface

Likely touch points:

- `sidecar/travel_planner_agent/agent_factory.py`
  - tighten the system prompt rules for preference text, hotel count, and attraction specificity.
- `sidecar/travel_planner_agent/agent_runtime.py`
  - add or extend post-processing after `extract_plan_report()` / validation.
- `sidecar/travel_planner_agent/schemas.py`
  - no schema change expected.
- `apps/desktop/src/components/report/AccommodationCards.vue`
  - ensure the existing hotel fields are rendered plainly.
- `apps/desktop/src/components/report/RecommendationList.vue`
  - ensure location note and reason are both visible.

## Test Plan

Backend tests:

- empty `preference_tags` yields a neutral `preference_fit`;
- placeholder preference text is normalized away;
- hotel output is capped at six items;
- hotel fields survive the normalization pass unchanged when present;
- attraction recommendations keep both location and reason text.

Frontend tests:

- hotel page renders six cards when six accommodations are present;
- hotel cards display the detail fields, not just the name;
- attraction cards display location hints and reasons.

## Acceptance Criteria

- No report contains `No specific preferences; general leisure trip` or similar placeholder-style empty-preference wording.
- Empty-preference reports use a neutral Chinese summary.
- Hotel recommendations show six items when the source can provide six.
- Hotel cards display concrete detail fields when available.
- Attraction cards show a location note and a reason.
- The change stays within existing protocol fields.

