# Overview Inflation Implementation Plan

**Goal:** Restore October US three-month inflation and make the overview readable at a glance.

**Approved design (revised by user):** One combined chart, with YoY and UK/Euro Area averages on the left axis and US annualized three-month trends on the right axis. Both axes fit the visible observations; labels explicitly identify the mapping. Preserve headline/core selection, MoM mode and the shared history picker. US trend is annualized; UK/EA trends are averages of YoY rates, explicitly labeled. Missing source observations remain gaps.

**Approaches:** A single shared scale makes annual inflation harder to read when US momentum is high; dual axes are ambiguous. The user requested one combined chart with independently fitted left and right axes.

**Architecture:** Existing React/Recharts component and overview data builder; no dependencies or source data changes.

- [x] Add regression tests for US trends without a prior-year observation and for genuine missing endpoints.
- [x] Calculate US trends from available index endpoints independently of annual-rate availability.
- [x] Combine annual/trend lines with independently fitted scales, explicit axis mapping, distinct line patterns and a paired tooltip.
- [x] Run data tests, TypeScript/lint checks and desktop/mobile browser layout checks.

Validation: all 395 repository tests pass, including the new desktop/mobile chart test; targeted ESLint passes. Regression reproduced before the data fix. Desktop/mobile screenshots inspected. Existing unrelated workspace edits preserved.
