/** State-derived compact notification popover over the existing renderer-owned nodes. */

export interface NotificationCenterElements {
  details: HTMLDetailsElement;
  summary: HTMLElement;
  badge: HTMLElement;
  panel: HTMLElement;
  empty: HTMLElement;
  announcement: HTMLElement;
  warningGroups: readonly HTMLElement[];
  notifications: readonly HTMLElement[];
  overflow: HTMLDetailsElement;
}

/** Count visible problems, treating each rendered warning as one notification and ready statuses as informational. */
export function activeNotificationCount(elements: Pick<NotificationCenterElements, "warningGroups" | "notifications">): number {
  return activeNotificationState(elements).entries.length;
}

/** Keep badge, empty state, accessibility label, and peer-popover behavior synchronized. */
export class NotificationCenter {
  private lastSignature: string | undefined;

  constructor(private readonly elements: NotificationCenterElements) {
    const { details, summary, overflow } = elements;
    details.addEventListener("toggle", () => {
      summary.setAttribute("aria-expanded", String(details.open));
      if (details.open) overflow.open = false;
    });
    overflow.addEventListener("toggle", () => {
      if (overflow.open) details.open = false;
    });
    this.refresh();
  }

  /** Recompute display state only from the renderer-owned notification DOM. */
  refresh(): number {
    const { announcement, badge, empty, panel, summary } = this.elements;
    const state = activeNotificationState(this.elements);
    const count = state.entries.length;
    badge.textContent = String(count);
    badge.hidden = count === 0;
    empty.hidden = count !== 0;
    panel.dataset.notificationCount = String(count);
    summary.setAttribute("aria-label", count === 0 ? "Notifications, no active notifications" : `Notifications, ${count} active`);
    if (state.signature !== this.lastSignature) {
      announcement.textContent = count === 0 ? "No active notifications." : `${count} active notification${count === 1 ? "" : "s"}.`;
      this.lastSignature = state.signature;
    }
    return count;
  }
}

/** Derive an internal comparison signature without exposing notification contents through the announcer. */
function activeNotificationState(elements: Pick<NotificationCenterElements, "warningGroups" | "notifications">): { entries: string[]; signature: string } {
  const warnings = elements.warningGroups.flatMap((group, groupIndex) => {
    const children = Array.from(group.children) as HTMLElement[];
    return children.length > 0
      ? children.flatMap((node, index) => problem(node) ? [signature(`warning-${groupIndex}`, index, node)] : [])
      : problem(group) ? [signature("warning-group", groupIndex, group)] : [];
  });
  const notifications = elements.notifications.flatMap((node, index) => problem(node) ? [signature("notification", index, node)] : []);
  const entries = [...warnings, ...notifications];
  return { entries, signature: JSON.stringify(entries) };
}

/** Build a stable internal identity for one active problem. */
function signature(kind: string, index: number, node: HTMLElement): string {
  return `${kind}:${index}:${node.dataset.state ?? ""}:${(node.textContent ?? "").replace(/\s+/g, " ").trim()}:${node.children.length}`;
}

/** A notification is active only while its renderer exposes a visible non-ready problem. */
function problem(node: HTMLElement): boolean {
  return !node.hidden && node.dataset.state !== "ready" && ((node.textContent ?? "").trim().length > 0 || node.children.length > 0);
}
