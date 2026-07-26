import type { AccommodationOption, BudgetItem, Recommendation, TransportOption } from "../../types";

export function transportLabel(direction: TransportOption["direction"]): "去程" | "返程" {
  return direction === "outbound" ? "去程" : "返程";
}

export function totalBudgetRange(items: BudgetItem[]): { min: number; max: number } | null {
  if (items.length === 0) return null;
  return items.reduce(
    (total, item) => ({ min: total.min + item.min_amount, max: total.max + item.max_amount }),
    { min: 0, max: 0 },
  );
}

export function needsVerification(
  transport: TransportOption[],
  accommodations: AccommodationOption[],
  attractions: Recommendation[],
): boolean {
  return [...transport, ...accommodations, ...attractions].some((item) => !item.realtime_verified);
}

export function showsVerificationNotice(
  transport: TransportOption[],
  accommodations: AccommodationOption[],
  attractions: Recommendation[],
  reminders: string[],
): boolean {
  return needsVerification(transport, accommodations, attractions) || reminders.some((reminder) => reminder.trim().length > 0);
}
