/** Accessible custom shell for a native select whose compact menu must open upward. */

import { bindViewMenuKeyboard } from "./menuKeyboard.js";

export interface CompactSelectElements {
  picker: HTMLDetailsElement;
  toggle: HTMLElement;
  active: HTMLElement;
  menu: HTMLElement;
}

export interface CompactSelectBinding {
  sync(): void;
}

export interface CompactMenuGeometry {
  left: number;
  top: number;
  width: number;
  maxHeight: number;
}

/** Cap presentation text without changing the native option label or value. */
export function truncateClosedLabel(value: string, maxCharacters: number): string {
  const characters = Array.from(value);
  if (characters.length <= maxCharacters) return value;
  if (maxCharacters <= 3) return characters.slice(0, maxCharacters).join("");
  return `${characters.slice(0, maxCharacters - 3).join("")}...`;
}

/** Keep one fixed composer menu above its trigger and inside the webview viewport. */
export function compactMenuGeometry(
  trigger: Pick<DOMRect, "left" | "right" | "top">,
  viewport: { width: number; height: number },
  content: { width: number; height: number },
): CompactMenuGeometry {
  const margin = 8;
  const gap = 4;
  const availableWidth = Math.max(0, viewport.width - margin * 2);
  const width = Math.min(
    availableWidth,
    Math.max(180, trigger.right - trigger.left, Math.min(content.width, 520)),
  );
  const left = Math.min(
    Math.max(margin, trigger.left),
    Math.max(margin, viewport.width - margin - width),
  );
  const maxHeight = Math.min(320, Math.max(0, trigger.top - gap - margin));
  const top = Math.max(margin, trigger.top - gap - Math.min(content.height, maxHeight));
  return { left, top, width, maxHeight };
}

/**
 * Project one hidden native select into an accessible details/menu control. The select remains the exact
 * profile-state authority; menu activation updates it and emits the same change event as the old native UI.
 */
export function bindCompactSelect(
  select: HTMLSelectElement,
  elements: CompactSelectElements,
  maxCharacters: number,
  fixedLabel?: string,
): CompactSelectBinding {
  const { picker, toggle, active, menu } = elements;

  const closeOtherPickers = (): void => {
    document.querySelectorAll<HTMLDetailsElement>(".composer-picker[open]").forEach((other) => {
      if (other !== picker) other.open = false;
    });
  };

  const positionMenu = (): void => {
    if (!picker.open) return;
    menu.style.width = "max-content";
    menu.style.maxHeight = "none";
    const bounds = toggle.getBoundingClientRect();
    const geometry = compactMenuGeometry(
      bounds,
      { width: window.innerWidth, height: window.innerHeight },
      { width: menu.scrollWidth, height: menu.scrollHeight },
    );
    menu.style.left = `${geometry.left}px`;
    menu.style.top = `${geometry.top}px`;
    menu.style.right = "auto";
    menu.style.bottom = "auto";
    menu.style.width = `${geometry.width}px`;
    menu.style.maxHeight = `${geometry.maxHeight}px`;
  };

  const sync = (): void => {
    const options = Array.from(select.options);
    const selectedIndex = select.selectedIndex;
    const selected = selectedIndex >= 0 ? options[selectedIndex] : undefined;
    const fullLabel = selected?.textContent ?? "";
    active.textContent = fixedLabel ?? truncateClosedLabel(fullLabel, maxCharacters);
    active.title = fullLabel || fixedLabel || "";
    const accessibleTitle = select.title || fullLabel;
    toggle.title = accessibleTitle;
    toggle.setAttribute("aria-label", accessibleTitle);
    toggle.setAttribute("aria-disabled", String(select.disabled));
    picker.dataset.disabled = String(select.disabled);
    if (select.disabled) picker.open = false;

    const buttons = options.map((option, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", "menuitemradio");
      button.setAttribute("aria-checked", String(index === selectedIndex));
      button.setAttribute("aria-label", option.textContent ?? "");
      button.textContent = option.textContent;
      button.title = option.title || option.textContent || "";
      button.disabled = select.disabled || option.disabled;
      button.tabIndex = -1;
      button.addEventListener("click", () => {
        picker.open = false;
        toggle.focus();
        if (button.disabled || (select.selectedIndex === index && !option.dataset.composerAction)) return;
        select.selectedIndex = index;
        select.dispatchEvent(new Event("change", { bubbles: true }));
      });
      return button;
    });
    menu.replaceChildren(...buttons);
    positionMenu();
  };

  toggle.addEventListener("click", (event: MouseEvent) => {
    closeOtherPickers();
    if (!select.disabled) return;
    event.preventDefault();
    picker.open = false;
  });
  picker.addEventListener("toggle", () => {
    toggle.setAttribute("aria-expanded", String(picker.open));
    if (picker.open) {
      closeOtherPickers();
      sync();
    }
  });
  window.addEventListener("resize", positionMenu);
  select.addEventListener("change", sync);
  bindViewMenuKeyboard(picker, toggle, menu);
  sync();
  return { sync };
}
