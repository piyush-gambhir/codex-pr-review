Full review: 3 changed file(s) in 2 shard(s), 2 pass(es).

- **src (2 files)**: The pricing helpers mis-handle discounts and empty carts.

**Across areas:** The coupon API changed without its callers.

Not reviewed: lib (1 file) (no answer within 10 minute(s)).

Full review comments:

- [P1] Convert the percentage to a fraction — src/pricing.ts:16
  For a 10% discount this returns a negative total.

  ```suggestion
    const discounted = subtotal - subtotal * (percent / 100);
  ```

- [P2] Update callers of applyCoupon — src/cart.ts:40-44
  `applyCoupon` now takes cents, but `cart.ts` still passes dollars:

  ```ts
  applyCoupon(total / 100)
  ```
