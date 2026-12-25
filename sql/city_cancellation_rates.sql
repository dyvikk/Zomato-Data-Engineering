-- City-level cancellation rates from the typed warehouse.
-- Denominator: all orders. Only cities with at least 10,000 orders are ranked.
SELECT
    r.city,
    COUNT(*) AS total_orders,
    COUNT(*) FILTER (WHERE o.order_status = 'Cancelled') AS cancelled_orders,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE o.order_status = 'Cancelled') / COUNT(*),
        2
    ) AS cancellation_rate_pct
FROM public.zomato_fact_orders AS o
JOIN public.zomato_dim_restaurants AS r ON r.id = o.r_id
WHERE NULLIF(BTRIM(r.city), '') IS NOT NULL
GROUP BY r.city
HAVING COUNT(*) >= 10000
ORDER BY cancellation_rate_pct DESC, total_orders DESC
LIMIT 10;
