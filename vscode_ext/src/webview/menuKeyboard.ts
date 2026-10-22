/** Shared managed-focus keyboard behavior for details-backed menus. */

export function bindViewMenuKeyboard(picker: HTMLDetailsElement, toggle: HTMLElement, menu: HTMLElement): void {
  const entries = (): HTMLElement[] =>
    Array.from(menu.querySelectorAll<HTMLElement>('[role="menuitemradio"],[role="menuitem"]'));
  const focusAt = (items: HTMLElement[], index: number): void => {
    if (items.length === 0) return;
    items[(index + items.length) % items.length].focus();
  };
  picker.addEventListener("toggle", () => {
    if (picker.open) focusAt(entries(), 0);
  });
  menu.addEventListener("keydown", (event: KeyboardEvent) => {
    if (!picker.open) return;
    const items = entries();
    const current = items.indexOf(document.activeElement as HTMLElement);
    switch (event.key) {
      case "ArrowDown":
        event.preventDefault();
        focusAt(items, current < 0 ? 0 : current + 1);
        break;
      case "ArrowUp":
        event.preventDefault();
        focusAt(items, current < 0 ? items.length - 1 : current - 1);
        break;
      case "Home":
        event.preventDefault();
        focusAt(items, 0);
        break;
      case "End":
        event.preventDefault();
        focusAt(items, items.length - 1);
        break;
      case "Enter":
      case " ":
        event.preventDefault();
        (document.activeElement as HTMLElement | null)?.click();
        break;
      case "Escape":
        event.preventDefault();
        event.stopPropagation();
        picker.open = false;
        toggle.focus();
        break;
      default:
        break;
    }
  });
}
