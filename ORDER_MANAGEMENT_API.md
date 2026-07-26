# Order Management API

A Django REST Framework app for initiating and managing customer orders. Orders reference products from the **sales** product catalogue and capture full client contact, delivery address, and payment information.

---

## Base URL

```
/api/orders/
```

All endpoints require a **JWT Bearer token** in the `Authorization` header:

```
Authorization: Bearer <access_token>
```

---

## Data Models

### Order

| Field | Type | Required | Notes |
|---|---|---|---|
| `order_number` | string | auto | Auto-generated, read-only |
| `client_name` | string | ✅ | Customer full name |
| `client_phone` | string | ✅ | 10-digit mobile or 7-digit landline |
| `client_email` | string | — | Optional email for confirmation |
| `client_pan` | string | — | PAN number for invoicing |
| `address_line_1` | string | ✅ | Street / locality |
| `address_line_2` | string | — | Landmark / building |
| `city` | string | — | Defaults to "Kathmandu" |
| `district` | string | — | e.g. Lalitpur |
| `province` | string | — | Province name/number |
| `postal_code` | string | — | — |
| `order_status` | enum | — | See status values below |
| `priority` | enum | — | LOW / NORMAL / HIGH / URGENT |
| `delivery_type` | enum | — | STANDARD / EXPRESS / SAME_DAY / PICKUP |
| `expected_delivery_date` | date | — | YYYY-MM-DD |
| `discount_amount` | float | — | Order-level discount |
| `shipping_charge` | float | — | Delivery fee |
| `tax_amount` | float | — | VAT / GST |
| `amount_paid` | float | — | Amount already collected |
| `payment_method` | enum | — | See values below |
| `payment_status` | enum | — | UNPAID / PARTIALLY_PAID / FULLY_PAID |
| `remarks` | string | — | Internal notes / delivery instructions |
| `reference_number` | string | — | Customer PO / external ref |
| `items` | array | ✅ | List of OrderItem objects |
| `sub_total` | float | auto | Computed from items |
| `total_amount` | float | auto | sub_total − discount + shipping + tax |
| `due_amount` | float | auto | total_amount − amount_paid |

**Order Status Values:** `PENDING` · `CONFIRMED` · `PROCESSING` · `SHIPPED` · `DELIVERED` · `CANCELLED` · `RETURNED`

**Payment Method Values:** `CASH` · `BANK_TRANSFER` · `ESEWA` · `KHALTI` · `CONNECTIPS` · `CHEQUE` · `COD`

---

### OrderItem

| Field | Type | Required | Notes |
|---|---|---|---|
| `product` | integer | ✅ | PK of a Product from the sales catalogue |
| `product_name` | string | — | Auto-populated from product if empty |
| `quantity` | integer | ✅ | Min 1 |
| `unit_price` | float | ✅ | Agreed selling price per unit |
| `discount` | float | — | Per-unit discount (default 0) |
| `row_total` | float | auto | (unit_price − discount) × quantity |
| `notes` | string | — | Item-specific instructions |

---

## Endpoints

### 1 — List Orders

```
GET /api/orders/
```

Returns all orders belonging to the authenticated user.

**Query Parameters (all optional):**

| Param | Example | Description |
|---|---|---|
| `status` | `PENDING` | Filter by order status |
| `client_phone` | `9812345678` | Partial match on phone |
| `client_name` | `Hari` | Partial match on name |
| `payment_status` | `UNPAID` | Filter by payment status |

**Response 200:**

```json
{
  "count": 1,
  "results": [
    {
      "id": 1,
      "order_number": "ORD-A1B2C3D4E5",
      "client_name": "Hari Bahadur",
      "client_phone": "9812345678",
      "address_line_1": "Thamel, Ward 26",
      "city": "Kathmandu",
      "order_status": "PENDING",
      "priority": "NORMAL",
      "delivery_type": "STANDARD",
      "sub_total": 2000.0,
      "total_amount": 1950.0,
      "due_amount": 1950.0,
      "payment_status": "UNPAID",
      "items": [ { "id": 1, "product": {...}, "quantity": 10, "row_total": 2000.0 } ],
      "created_at": "2026-07-26T10:00:00Z"
    }
  ]
}
```

---

### 2 — Create Order

```
POST /api/orders/
Content-Type: application/json
```

**Minimum required payload:**

```json
{
  "client_name": "Sita Devi",
  "client_phone": "9856789012",
  "address_line_1": "New Road, Ward 15",
  "items": [
    {
      "product": 5,
      "quantity": 5,
      "unit_price": 200.0
    }
  ]
}
```

**Full payload with all optional fields:**

```json
{
  "client_name": "Sita Devi",
  "client_phone": "9856789012",
  "client_email": "sita@example.com",
  "client_pan": "987654321",
  "address_line_1": "New Road, Ward 15",
  "address_line_2": "Blue Building, 2nd Floor",
  "city": "Pokhara",
  "district": "Kaski",
  "province": "Gandaki",
  "postal_code": "33700",
  "order_status": "PENDING",
  "priority": "HIGH",
  "delivery_type": "EXPRESS",
  "expected_delivery_date": "2026-08-02",
  "discount_amount": 50.0,
  "shipping_charge": 100.0,
  "tax_amount": 0.0,
  "amount_paid": 500.0,
  "payment_method": "ESEWA",
  "payment_status": "PARTIALLY_PAID",
  "remarks": "Fragile items, handle with care",
  "reference_number": "PO-2026-001",
  "items": [
    {
      "product": 5,
      "quantity": 5,
      "unit_price": 200.0,
      "discount": 10.0,
      "notes": "Check expiry date"
    },
    {
      "product": 8,
      "quantity": 2,
      "unit_price": 350.0
    }
  ]
}
```

**Response 201:** Full order object.

**Validation Errors 400:**

```json
{
  "items": ["An order must contain at least one product item."],
  "client_phone": ["Phone number must be 7 (landline) or 10 (mobile) digits."]
}
```

---

### 3 — Get Single Order

```
GET /api/orders/<id>/
```

**Response 200:** Full order object with nested items and product details.

**Response 404:**

```json
{ "detail": "Order with id=99 not found." }
```

---

### 4 — Full Update Order

```
PUT /api/orders/<id>/
Content-Type: application/json
```

Replaces **all** fields and **all items** with the provided data. Send the full payload.

**Response 200:** Updated order object.

---

### 5 — Partial Update Order

```
PATCH /api/orders/<id>/
Content-Type: application/json
```

Update only the fields you send. If `items` is included, **all existing items are replaced**.

**Example — change shipping charge:**

```json
{ "shipping_charge": 150.0 }
```

**Example — mark as fully paid:**

```json
{
  "amount_paid": 1950.0,
  "payment_status": "FULLY_PAID"
}
```

**Response 200:** Updated order object.

---

### 6 — Update Order Status Only

```
PATCH /api/orders/<id>/status/
Content-Type: application/json
```

Lightweight endpoint — only updates `order_status` and `remarks`.

**Request Body:**

```json
{
  "order_status": "CONFIRMED",
  "remarks": "Confirmed by warehouse team."
}
```

**Response 200:**

```json
{
  "detail": "Order status updated.",
  "order_number": "ORD-A1B2C3D4E5",
  "order_status": "CONFIRMED"
}
```

---

### 7 — Delete Order

```
DELETE /api/orders/<id>/
```

> ⚠️ Only orders with status `PENDING` or `CANCELLED` can be deleted.

**Response 200:**

```json
{ "detail": "Order deleted successfully." }
```

**Response 400:**

```json
{
  "detail": "Cannot delete an order with status 'SHIPPED'. Only PENDING or CANCELLED orders can be deleted."
}
```

---

### 8 — List Order Items

```
GET /api/orders/<order_id>/items/
```

Returns all line items with full product details.

---

### 9 — Add Item to Order

```
POST /api/orders/<order_id>/items/
Content-Type: application/json
```

Adds a new line item. Order totals recalculate automatically.

```json
{
  "product": 12,
  "quantity": 3,
  "unit_price": 450.0,
  "notes": "Gift wrap requested"
}
```

**Response 201:** The new item with full product details.

---

### 10 — Update Order Item

```
PATCH /api/orders/<order_id>/items/<item_id>/
Content-Type: application/json
```

```json
{
  "quantity": 5,
  "unit_price": 420.0
}
```

**Response 200:** Updated item. Order totals recalculated.

---

### 11 — Delete Order Item

```
DELETE /api/orders/<order_id>/items/<item_id>/
```

> ⚠️ Cannot remove the last remaining item from an order.

**Response 200:**

```json
{ "detail": "Item removed from order." }
```

---

### 12 — Product Catalogue (for dropdown)

```
GET /api/orders/products/?search=barley
```

Returns all **active** products owned by the authenticated user. Use to populate the product-selection dropdown when creating orders.

**Response 200:**

```json
{
  "count": 15,
  "results": [
    {
      "id": 5,
      "name": "Barley 1kg",
      "brand": "NatureFarm",
      "size": "1kg",
      "color": null,
      "status": true,
      "slug": "barley-1kg-a1b2c3d4e"
    }
  ]
}
```

---

## Full URL Reference Table

| Method | URL | Description |
|---|---|---|
| `GET` | `/api/orders/` | List all orders |
| `POST` | `/api/orders/` | Create new order |
| `GET` | `/api/orders/<id>/` | Get single order |
| `PUT` | `/api/orders/<id>/` | Full update order |
| `PATCH` | `/api/orders/<id>/` | Partial update order |
| `DELETE` | `/api/orders/<id>/` | Delete order |
| `PATCH` | `/api/orders/<id>/status/` | Update status only |
| `GET` | `/api/orders/<id>/items/` | List order items |
| `POST` | `/api/orders/<id>/items/` | Add item to order |
| `PATCH` | `/api/orders/<id>/items/<item_id>/` | Update single item |
| `DELETE` | `/api/orders/<id>/items/<item_id>/` | Remove single item |
| `GET` | `/api/orders/products/` | Product catalogue for dropdown |

---

## Frontend Integration Workflow

### Step 1 — Load Products for Dropdown

```js
const loadProducts = async (token, search = '') => {
  const url = `/api/orders/products/${search ? '?search=' + search : ''}`;
  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${token}` }
  });
  const { results } = await res.json();
  return results; // [{ id, name, brand, size, ... }]
};
```

### Step 2 — Create an Order

```js
const createOrder = async (token, formData) => {
  const res = await fetch('/api/orders/', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`
    },
    body: JSON.stringify({
      client_name: formData.clientName,
      client_phone: formData.clientPhone,
      address_line_1: formData.address,
      city: formData.city,
      payment_method: formData.paymentMethod,
      items: formData.items.map(i => ({
        product: i.productId,
        quantity: i.quantity,
        unit_price: i.price,
        discount: i.discount || 0
      }))
    })
  });
  if (!res.ok) throw await res.json();
  return res.json(); // { id, order_number, total_amount, ... }
};
```

### Step 3 — Update Order Status

```js
const updateStatus = async (token, orderId, newStatus) => {
  const res = await fetch(`/api/orders/${orderId}/status/`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`
    },
    body: JSON.stringify({ order_status: newStatus })
  });
  return res.json();
};
```

### Step 4 — Add Extra Item to Order

```js
const addItem = async (token, orderId, item) => {
  const res = await fetch(`/api/orders/${orderId}/items/`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`
    },
    body: JSON.stringify({
      product: item.productId,
      quantity: item.quantity,
      unit_price: item.price
    })
  });
  return res.json();
};
```

---

## Error Handling Reference

All errors use standard DRF format:

```json
{ "field_name": ["Error message."] }
```

or for non-field errors:

```json
{ "detail": "Human-readable error." }
```

| HTTP Status | Meaning |
|---|---|
| `200` | OK |
| `201` | Created |
| `400` | Validation / business rule error |
| `401` | Unauthenticated — provide JWT token |
| `403` | Forbidden — wrong user |
| `404` | Order / item not found |

---

## Database Setup

```sql
-- Run once if the schema doesn't exist yet:
CREATE SCHEMA IF NOT EXISTS order_data;
```

```bash
# Generate the migration (already committed):
python manage.py makemigrations order_management

# Apply migration to create tables:
python manage.py migrate
```

Tables created:
- `order_data.order`
- `order_data.order_item`

---

## Important Notes

- **Totals auto-compute** — `sub_total`, `total_amount`, `due_amount` are always recalculated on save. Do **not** send them in write requests.
- **Products scoped to user** — the product catalogue only returns items owned by the authenticated user.
- **Deletion restriction** — only `PENDING` or `CANCELLED` orders can be deleted.
- **Item minimum** — cannot delete the last item on an order; add a replacement first.
- **Product name snapshot** — `product_name` on each item is set at order time and stays unchanged even if the product name later changes, preserving historical accuracy.
