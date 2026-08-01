import assert from "node:assert/strict";
import { test } from "node:test";

import { bindCompactSelect, compactMenuGeometry } from "../../extension/src/webview/compactSelect";

class FakeElement {
  readonly attributes: Record<string, string> = {};
  readonly dataset: Record<string, string> = {};
  readonly style: Record<string, string> = {};
  readonly listeners = new Map<string, Array<(event: any) => void>>();
  children: FakeElement[] = [];
  textContent = "";
  title = "";
  type = "";
  disabled = false;
  tabIndex = 0;
  open = false;
  scrollWidth = 240;
  scrollHeight = 300;

  addEventListener(type: string, listener: (event: any) => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }
  dispatchEvent(event: { type: string }): boolean {
    for (const listener of this.listeners.get(event.type) ?? []) listener(event);
    return true;
  }
  setAttribute(name: string, value: string): void { this.attributes[name] = value; }
  replaceChildren(...children: FakeElement[]): void { this.children = children; }
  querySelectorAll(): FakeElement[] {
    return this.children.filter((child) => child.attributes.role === "menuitemradio" || child.attributes.role === "menuitem");
  }
  getBoundingClientRect(): Pick<DOMRect, "left" | "right" | "top"> {
    return { left: 80, right: 150, top: 500 };
  }
  focus(): void {}
  click(): void {
    this.dispatchEvent({ type: "click", preventDefault: () => undefined, stopPropagation: () => undefined } as any);
  }
}

class FakeOption extends FakeElement {
  value = "";
  selected = false;
}

class FakeSelect extends FakeElement {
  options: FakeOption[] = [];
  selectedIndex = -1;
  get value(): string { return this.selectedIndex >= 0 ? this.options[this.selectedIndex]?.value ?? "" : ""; }
}

test("compact profile menus cap only closed presentation and dispatch exact full native values upward", () => {
  const previousDocument = (globalThis as any).document;
  const previousEvent = (globalThis as any).Event;
  const previousWindow = (globalThis as any).window;
  const openPickers: FakeElement[] = [];
  try {
    (globalThis as any).document = {
      activeElement: null,
      createElement: () => new FakeElement(),
      querySelectorAll: (selector: string) => selector === ".composer-picker[open]"
        ? openPickers.filter((entry) => entry.open)
        : [],
    };
    (globalThis as any).Event = class {
      constructor(readonly type: string, readonly init?: unknown) {}
    };
    (globalThis as any).window = {
      innerWidth: 400,
      innerHeight: 600,
      addEventListener: () => undefined,
    };
    const first = new FakeOption();
    first.value = "provider-one";
    first.textContent = "Provider one";
    first.selected = true;
    const second = new FakeOption();
    second.value = "provider-two-exact";
    second.textContent = "Provider two with a deliberately long full label";
    second.title = "Full provider tooltip";
    const select = new FakeSelect();
    select.options = [first, second];
    select.selectedIndex = 0;
    select.title = "Provider: Provider one";
    const picker = new FakeElement();
    const otherPicker = new FakeElement();
    openPickers.push(picker, otherPicker);
    const toggle = new FakeElement();
    const active = new FakeElement();
    const menu = new FakeElement();
    let changes = 0;
    select.addEventListener("change", () => { changes += 1; });

    const binding = bindCompactSelect(
      select as unknown as HTMLSelectElement,
      { picker, toggle, active, menu } as any,
      15,
    );
    assert.equal(active.textContent, "Provider one");
    assert.equal(menu.children[1]?.textContent, second.textContent, "the open menu keeps the full label");
    assert.equal(menu.children[1]?.title, second.title, "the open menu keeps the full tooltip");
    assert.equal(menu.children[1]?.attributes["aria-label"], second.textContent);

    let prevented = 0;
    otherPicker.open = true;
    toggle.dispatchEvent({ type: "click", preventDefault: () => { prevented += 1; } } as any);
    assert.equal(prevented, 0, "enabled activation is left to native details behavior");
    assert.equal(otherPicker.open, false, "activating Model closes an already-open Service picker");
    picker.open = true;
    picker.dispatchEvent({ type: "toggle" });
    assert.equal(toggle.attributes["aria-expanded"], "true");
    assert.deepEqual(
      { left: menu.style.left, top: menu.style.top, width: menu.style.width, maxHeight: menu.style.maxHeight },
      { left: "80px", top: "196px", width: "240px", maxHeight: "320px" },
      "the open menu is fixed above its trigger within the viewport",
    );
    toggle.dispatchEvent({ type: "click", preventDefault: () => { prevented += 1; } } as any);
    assert.equal(prevented, 0, "native close activation is not double-toggled by JavaScript");
    picker.open = false;
    picker.dispatchEvent({ type: "toggle" });
    assert.equal(toggle.attributes["aria-expanded"], "false");

    menu.children[1]?.click();
    assert.equal(select.value, "provider-two-exact", "the exact untruncated value remains authoritative");
    assert.equal(changes, 1, "custom activation emits the native change path exactly once");
    select.title = `Provider: ${second.textContent}`;
    binding.sync();
    assert.equal(active.textContent, "Provider two...");
    assert.equal(Array.from(active.textContent).length, 15, "15 text characters plus the adjacent chevron fit the 16-character control budget");
    assert.equal(toggle.title, `Provider: ${second.textContent}`, "the full selected value remains in the tooltip");

    select.selectedIndex = -1;
    binding.sync();
    assert.equal(menu.children.every((entry) => entry.attributes["aria-checked"] === "false"), true, "no host selection never marks the first choice current");
    menu.children[0]?.click();
    assert.equal(select.selectedIndex, 0, "the first visible choice remains selectable from an exact no-selection state");
    assert.equal(changes, 2);

    select.disabled = true;
    binding.sync();
    otherPicker.open = true;
    toggle.dispatchEvent({ type: "click", preventDefault: () => { prevented += 1; } } as any);
    assert.equal(picker.open, false, "a disabled compact selector remains closed");
    assert.equal(otherPicker.open, false, "a disabled Model activation still closes a stale Service picker");
    assert.equal(prevented, 1, "only disabled activation suppresses native details behavior");
  } finally {
    (globalThis as any).document = previousDocument;
    (globalThis as any).Event = previousEvent;
    (globalThis as any).window = previousWindow;
  }
});

test("compact menu geometry clamps wide content while preserving upward opening", () => {
  assert.deepEqual(
    compactMenuGeometry(
      { left: 360, right: 430, top: 100 },
      { width: 400, height: 600 },
      { width: 500, height: 300 },
    ),
    { left: 8, top: 8, width: 384, maxHeight: 88 },
  );
});
