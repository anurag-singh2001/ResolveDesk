---
name: ui-standards
description: ResolveDesk interface rules and done checklist for loading, empty and error states, optimistic updates, layout, tokens, contrast, keyboard, motion and scroll. Use when building, changing or reviewing any web screen.
---

# ResolveDesk UI standards

If a rule here conflicts with CLAUDE.md or docs/DECISIONS.md, those win.
Report the conflict.

## 1. Never claim more than the server confirmed
| Action | On click |
| --- | --- |
| Filters, tabs, sorting, opening panels, saved view choices, marking a notice read | May update at once. Undo it and say why if the server refuses. |
| Approve, reject, refund, voucher, campaign, policy publish, consent, privacy request, case status | Show "Sending…", disable the button, wait for the server. Never show the result early. |

- A timeout on the second group is "unknown", not "failed". Say "We're checking
  what happened", then read the current status. Offer to send again only if the
  server shows it did not go through, and reuse the same idempotency key or rely
  on a server-side duplicate guard (for example, one decision per proposal).
- If someone else already decided, show their decision, not a generic error.

## 2. Every screen handles these states
| State | Show |
| --- | --- |
| First load | Skeleton in the shape and size of the real content. None if data arrives in about 200 ms. |
| Refresh | Keep the old content, add a small "Updating" sign. Never go back to a skeleton. |
| Nothing yet | What will appear here, and the next step if this role has one. |
| Filter found nothing | Say so, with "Clear filters". |
| Too little data | Keep the existing "too few to judge" wording. |
| No data source | "No payout data yet" style wording. Never ₹0 for something unknown. |
| Failed to load | What failed, in plain words, and "Try again". Only that section fails, not the page. |
| No connection | Say it is offline and keep what is already on screen. |
| Signed out | Ask to sign in, then return to the same page. |
| No access or not found | The existing "We couldn't find that". Never hint that the record exists. |

"Try again" re-reads data. It must never repeat a money action.

## 3. Design tokens
- Colour, spacing, type size, radius, layer and motion values come from one shared
  token file. No raw values in new or changed code; existing ChaiUI status classes
  may stay until their screen is reworked. No shadows (ChaiUI).
- Name tokens by purpose (text-muted, surface, danger), not by colour.
- Light and dark set the same names. No component checks the theme itself.
- No business name, outlet word or delivery-app name in components. Those come
  from the business's settings.

## 4. Contrast
- Text: at least 4.5:1. Large text: at least 3:1.
- Input borders, icons that carry meaning, focus rings and chart marks: at
  least 3:1 against what is next to them.
- Colour is never the only sign. Pair it with a word or an icon.
- Check both themes, including muted text, disabled-looking text and badges.

## 5. Layout
- Works from 320 px up with no sideways page scrolling. Wide tables become
  cards on a phone or scroll inside their own box.
- Reserve space for anything that loads late: images, charts, banners, counts.
  Layout shift score (CLS) stays at or under 0.1.
- New items must not push the list while someone is reading or about to click.
  Show "3 new, show them".
- Long names, large rupee amounts, Hindi text and 200% zoom do not break it.
- Tap targets are at least 24 by 24 px everywhere. Aim for 44 px on phones.

## 6. Buttons and feedback
- Hover, focus, pressed, busy and disabled each look different.
- Pressed feedback is immediate. Busy keeps the button's width.
- A second click while busy does nothing.
- Success messages say what happened ("Refund approved, waiting for payment"),
  never just "Done". Errors stay until dismissed.
- If a button is disabled, the reason is visible nearby.

## 7. Keyboard and screen readers
- Everything works with Tab, Shift+Tab, Enter, Space and Escape, in reading
  order. Use real buttons, links and form fields before custom ones.
- The focus ring is always visible and never hidden behind a sticky bar.
- A dialog keeps focus inside, closes on Escape, and returns focus to the
  button that opened it.
- After moving to a new page, focus goes to its main heading and the browser
  tab title changes. A "Skip to content" link comes first.
- Form errors sit next to the field, are linked to it, and focus moves to the
  first one. What the person typed is kept.
- Changes that appear without a page load are announced politely.
- No single-key shortcut for approve, reject or send.

## 8. Motion and scroll
- Motion lasts 150 to 300 ms and uses opacity or transform only.
- With reduced motion on, movement and shimmer stop. State changes stay visible.
- A page transition never delays input or the new content.
- Going back restores the scroll position, filters, tab and page number. Keep
  filters in the address so a link or refresh shows the same view.
- A new page starts at the top. A link to a section goes to that section.

## Done checklist
- [ ] All states in section 2 that this screen can reach are built and tested
- [ ] No early success on a section 1 waiting action
- [ ] 320, 390, 768 and 1280 px, light and dark
- [ ] The main task can be finished with the keyboard alone
- [ ] Contrast checked in both themes
- [ ] Reduced motion checked
- [ ] Back returns to the same place
- [ ] No raw colour or spacing values added, no shadows
- [ ] Client mode and both demo businesses still look right
- [ ] `make web-test` and `make web-build` (includes the type check) pass
