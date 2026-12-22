# Test Cases: <Module Name>

- **Module:** <e.g. Orders>
- **Layer(s):** <Domain | Application | Infrastructure | API | MVC>
- **Last updated:** <YYYY-MM-DD>
- **Ticket format:** Azure Boards work item ID, for example `WI-1234` or `1234`. Only where the repo allows it (`SEA_TICKET_MODE=optional`): `N/A - <reason>`
- **Related ADR:** <ADR-000 or N/A>

## Status legend

| Status | Meaning |
|---|---|
| Draft | Written, not yet reviewed |
| Ready | Reviewed, awaiting implementation |
| Automated | Covered by an automated test (see "Automated test") |
| Obsolete | Remove before merge |

## Test case index

| ID | Ticket | Title | Status |
|---|---|---|---|
| TC-ORD-001 | WI-1234 | Create order with valid items | Automated |
| TC-ORD-002 | WI-1234 | Reject order with empty items | Automated |

---

## TC-ORD-001: Create order with valid items

- **Ticket:** WI-1234
- **Acceptance criteria:** AC-1 (an order is created when all items are valid)
- **Type:** Integration
- **Status:** Automated
- **Automated test:** `Orders.Application.Tests.CreateOrderHandlerTests.Handle_ValidItems_CreatesOrder`

**Description**
A customer submits an order with at least one valid item; the system persists it and returns the new order ID.

**Precondition**
- Product `SKU-DUMMY-001` exists with stock >= 5
- Caller is authenticated with role `Customer` (test user `user.dummy@example.test`)

**Steps**
1. Send `POST /api/orders` with body:
   ```json
   { "customerId": "11111111-1111-1111-1111-111111111111",
     "items": [ { "sku": "SKU-DUMMY-001", "quantity": 2 } ] }
   ```
2. Read the response.

**Expected result**
- HTTP `201 Created` with a `Location` header pointing to the new order
- Order row exists with status `Pending`
- Stock for `SKU-DUMMY-001` is reduced by 2

---

## TC-ORD-002: Reject order with empty items

- **Ticket:** WI-1234
- **Acceptance criteria:** AC-2 (an order without items is rejected)
- **Type:** Unit
- **Status:** Automated
- **Automated test:** `Orders.Application.Tests.CreateOrderValidatorTests.Validate_EmptyItems_Fails`

**Description**
Validation must fail when the items list is empty.

**Precondition**
- Caller is authenticated

**Steps**
1. Send `POST /api/orders` with `"items": []`.

**Expected result**
- HTTP `400 Bad Request` (ProblemDetails)
- Error references the `items` field
- No order is persisted
