# Workspace UX pass — 27 November 2026

Scope: shared workspace navigation, investment discovery, fund/stock purchase entry points. Existing account data, AI behavior, risk policy and money confirmation stay with the backend.

## Design decisions

- Keep the existing forest bank header, navy investment actions, typography and light/dark theme tokens.
- Desktop primary navigation: Home, Transfers, Spending, Invest, Markets, Assistant.
- Mobile primary navigation: Home, Invest, Markets, Assistant; More opens all services. This prioritizes the investment focus of this demo. Transfers remain reachable from Home and All services.
- A shared service directory groups everyday banking, save/invest, and help/channels. It is scrollable on short screens, has a persistent Close control, traps keyboard focus, supports Escape and restores focus.
- A product detail belongs to its parent: funds activate Invest, stocks activate Markets, confirmation activates Assistant.
- Invest manages holdings and product discovery; Markets supplies prices, charts and research. These roles are stated on each page.

## Findings addressed

| Finding | Impact | Change |
|---|---|---|
| Desktop header presents ten peer destinations | Weak priority and crowded navigation | Six core destinations plus a grouped service directory |
| Invest and Markets hidden on mobile | Extra steps in core demo journeys | Direct bottom navigation entries |
| Stock pages lose navigation context | Harder to understand current section | Shared parent-route mapping and page titles |
| Fund holdings and plans precede discovery on a long page | Customers must scroll past unrelated tasks | Explore funds / My holdings / Monthly plans views |
| Large rows of company/type buttons dominate Funds | Many competing controls before content | Search plus two labelled selects and suitability filter |
| Fund list emphasizes Monthly over Buy | Purchase hierarchy differs from detail pages | Buy primary, Monthly secondary |
| Research actions compete with purchase actions | Unclear next step | Research secondary; fund supporting actions on separate row |
| Stock market selector is below chart on mobile | Excessive scrolling to change instrument | Top-level instrument selector, with selected region and search in URL |
| Moving quotes only pause on hover/focus | Touch users lack persistent pause | Explicit Pause/Resume control |
| Fund tabs lack arrow navigation | Incomplete keyboard interaction | Roving focus with Left/Right/Home/End |
| Review buttons read like immediate execution | Unclear transition into confirmation | Explicit review wording; confirmation process unchanged |

## Interaction rules for subsequent changes

1. Navigation uses links; actions use buttons. Always make the next step predictable from the label.
2. Place a page's main action beside its title or in its purchase panel. Keep research/help secondary.
3. Preserve product, purchase mode and filters in the URL where feasible.
4. Show compact account-based evidence beside estimates; put longer explanations behind disclosure controls.
5. Do not invent product channels, figures or suitability results to fill UI space.
6. Every new label has English and Chinese text.
7. On mobile, inspect primary controls before the long content; no horizontal page overflow.
8. Money still requires the existing review and verification flow.

## Validation and limits

Production TypeScript/Vite build and whitespace checks passed. Browser checks cover desktop and mobile fund navigation/search, persistent filters between fund views, Monthly-to-fund-page navigation, stock Buy navigation, parent-section selection, quote pause, and services-dialog keyboard containment/Escape/focus restoration. No money was moved during this UX pass.

This is an expert review and implementation pass, not a user study or a claim of WCAG conformance. Follow-up audit candidates: transfer form grouping, recurring-charge management, long assistant result cards, screen-reader testing and contrast measurements.

## Cards, Invest and Markets follow-up

Cards now uses a card picker and one selected-card management panel. Freeze/unfreeze, the daily spending limit, payment controls, and lost-card reporting are separated into distinct sections. Settings show their saved state with an explicit action button and keep the existing Foxy confirmation flow. Pending or lost cards no longer offer unfreeze controls. New virtual card remains a page-level action; Security stays in its own tab.

Savings products moved from Cards to a dedicated Invest tab, with a discovery link and a redirect for older Cards savings links. Investment headers are smaller and distinguish fund discovery from market research. Markets places Buy first in a separate action row below the quote, followed by AI view, Sell when held, and an overflow menu for supporting actions. Fund details is in that menu.

Validation: production frontend build and whitespace checks passed. Browser checks covered desktop and 390px mobile layouts, changing the selected card and its corresponding limit/settings, Security navigation, Cards-to-Savings navigation, wrapped Invest tabs, and Market action placement. No card settings or balances were changed. This follow-up is local only.

User preference update: restored all desktop navigation links to the top header (including Cards, Subscriptions, WeChat and History). The mobile service directory and redesigned page layouts remain.

## Direct actions remain in context

Stock purchases now review inline on the stock page. Fund purchases and monthly plans, bank products, gold, deposits, card changes, price alerts and assistant payment-permission controls use structured forms and on-page review dialogs. Amounts are entered by the customer rather than silently supplied by preset chat messages. Monthly plans expose the amount, day and optional first purchase.

The screens endpoint allows these specific registered actions and uses the same bank resolution, suitability, confirmation, verification and audit machinery. No AI planner is needed to interpret a button with explicit form values; conversational advice still uses the assistant. Missing details and disclosures render inside the review. Closing a modal cancels an unconfirmed request; successful changes invalidate account, holding and permission queries.

Local browser checks covered card-limit review/cancel, a bank monthly plan and its nested verification dialog, a two-share stock review/cancel, and a flexible-deposit review/cancel. No browser test submitted final approval or moved money. Desktop and narrow layouts were inspected. Backend tests cover the screen action allowlist, invalid amounts, unchanged state before approval, stronger checks for relaxed permissions, disclosures, suitability and verified execution with fake data.
