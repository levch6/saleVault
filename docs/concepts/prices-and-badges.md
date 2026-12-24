# Prices, discounts and badges

## Money

Prices are stored as integers in minor units (kopecks) in columns ending in `_minor`, so no rounding errors creep in. The API returns whole hryvnias (`*_minor / 100`, rounded half up), and the UI formats them the Ukrainian way, for example `17 899` followed by the hryvnia sign.

## Discounts

| Value | Definition |
|---|---|
| Discount | `100 * (1 - price / regular price)` in whole percent, rounded the way the shop rounds its own badges: truncated for PRM, Answear.ua and Modivo (48.5% is -48%). TSUM Outlet rounds its percent to steps of 5 (a third off is shown as 35%), so the exact percent is computed for it, truncated too. Saks85 shows no percent; its discounts are whole percents, so truncation gives the same value. |
| Honest discount | the same formula against the lowest price of the last 30 days, when the shop reports one that is higher than the current price; otherwise empty. It shows whether a sale price is really lower than the recent normal price. |
| Savings | regular price minus current price. |

The catalog sorts by discount, biggest first, and breaks ties by bigger savings. Other sorts: honest discount, savings, price (both directions) and newest. Items without an honest discount come last in that sort.

The cards show the honest discount under the price ("-16% from the 30-day low", or "Not below the 30-day low" when the current price is not lower). Items of shops that do not report a 30-day price (Saks85, Modivo and TSUM Outlet) have no such line.

## The same item in other shops

Two items of different shops are the same one when a size of each has the same EAN (12 digits or more; shorter codes are a shop's own numbers). A card names another shop only when the item costs less there; the item drawer lists every shop that has it, with the price difference and the sizes in stock. Items that left the sale or have no size in stock are left out. Only PRM and Answear.ua publish EANs, so the comparison covers these two for now.

## Price history

The history is a change log: a row is written when an item is first seen and whenever its price, regular price or 30-day lowest price changes. Runs that see the same prices add nothing. The item drawer draws this log as a chart.

The current state of every item is also kept on the item itself (price, discount, previous price, the run of the last change), so lists and filters never need the history table.

## In the sale or not

An item is **active** while it is in the sale. It becomes inactive only after two successful runs in a row did not see it: the shop's API sometimes orders equal items differently between requests, so a single run can miss a few items, and one miss should not remove them. Partial, failed and cancelled runs never deactivate anything. An item that shows up again becomes active again.

Inactive items disappear from the catalog but stay in favorites, marked "Not in sale".

## Badges

Badges compare the latest finished run of a shop with the one before it.

| Badge | Shown when |
|---|---|
| **NEW** | the item was first seen in the shop's latest finished run, and the shop had an earlier run (the very first run marks nothing as new) |
| **cheaper** | the item's price changed in the shop's latest finished run and went down; hovering shows the previous price |

The sidebar filters **New since last run** and **Got cheaper** use the same definitions.

## Sizes

Every size of an item is stored with the shop's availability. `IN_STOCK` and `LAST` count as in stock; other values do not. Saks85 marks sold-out sizes on its cards; they count as out of stock. Modivo lists every size with its stock level: few left is stored as `LAST`, more as `IN_STOCK`, none as `OUT_OF_STOCK`. TSUM Outlet marks sizes that are sold out or down to the last piece (`LAST`). The size filter and **Only my sizes** match sizes in stock only. Saved sizes are compared by label (for example `M`, `43`, `W32`) and are highlighted on the cards.

## Favorites

Starring an item records the price at that moment. The Favorites page shows the change since then (negative means cheaper) and keeps items that left the sale.
