-- Zomato analytics starter queries
-- Read-only queries against the new typed tables in database zomato_dw.
-- Sales queries use Delivered orders so cancellations/refunds are not counted as completed sales.

-- 1) Basic dataset scope and order-status counts
SELECT
    currency,
    order_status,
    COUNT(*) AS orders,
    MIN(order_date) AS first_order_date,
    MAX(order_date) AS last_order_date
FROM public.zomato_fact_orders
GROUP BY currency, order_status
ORDER BY currency, orders DESC;

-- 2) Delivered-order KPIs by currency
SELECT
    currency,
    COUNT(*) AS delivered_orders,
    SUM(sales_amount) AS delivered_sales,
    ROUND(AVG(sales_amount), 2) AS average_delivered_order
FROM public.zomato_fact_orders
WHERE order_status = 'Delivered'
GROUP BY currency
ORDER BY currency;

-- 3) Monthly delivered sales
SELECT
    DATE_TRUNC('month', order_date)::date AS month,
    currency,
    COUNT(*) AS delivered_orders,
    SUM(sales_amount) AS delivered_sales
FROM public.zomato_fact_orders
WHERE order_status = 'Delivered'
  AND order_date IS NOT NULL
GROUP BY 1, 2
ORDER BY 1, 2;

-- 4) Top cuisine labels by delivered sales
SELECT
    cuisine,
    currency,
    COUNT(*) AS delivered_orders,
    SUM(sales_amount) AS delivered_sales
FROM public.zomato_fact_orders
WHERE order_status = 'Delivered'
  AND cuisine IS NOT NULL
GROUP BY cuisine, currency
ORDER BY delivered_sales DESC
LIMIT 10;

-- 5) Top restaurants by delivered sales
SELECT
    r.id AS restaurant_id,
    r.name,
    r.city,
    o.currency,
    COUNT(*) AS delivered_orders,
    SUM(o.sales_amount) AS delivered_sales
FROM public.zomato_fact_orders AS o
JOIN public.zomato_dim_restaurants AS r ON r.id = o.r_id
WHERE o.order_status = 'Delivered'
GROUP BY r.id, r.name, r.city, o.currency
ORDER BY delivered_sales DESC
LIMIT 10;

-- 6) Most ordered food by delivered quantity
SELECT
    f.item,
    SUM(i.quantity) AS delivered_quantity,
    COUNT(*) AS delivered_order_lines
FROM public.zomato_fact_order_items AS i
JOIN public.zomato_fact_orders AS o ON o.order_id = i.order_id
JOIN public.zomato_dim_food AS f ON f.f_id = i.f_id
WHERE o.order_status = 'Delivered'
GROUP BY f.item
ORDER BY delivered_quantity DESC
LIMIT 10;

-- 7) Review rating overview
SELECT
    COUNT(*) AS reviews,
    ROUND(AVG(rating), 2) AS average_rating,
    MIN(review_date) AS first_review_date,
    MAX(review_date) AS last_review_date
FROM public.zomato_fact_reviews;
