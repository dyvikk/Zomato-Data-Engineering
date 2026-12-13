-- Create the project-owned Zomato staging and typed warehouse tables.
-- Run this while connected to the intended project database (default: zomato_dw).
-- This script only creates missing tables. It does not drop, truncate, or alter
-- existing tables, including legacy dim_*/fact_* tables.

BEGIN;

-- Raw landing tables. Keep source values as TEXT so parsing happens in the
-- warehouse refresh, where conversion errors roll back the transaction.
CREATE TABLE IF NOT EXISTS public.stg_dim_food (
    f_id TEXT,
    item TEXT,
    veg_or_non_veg TEXT
);

CREATE TABLE IF NOT EXISTS public.stg_dim_restaurants (
    id TEXT,
    name TEXT,
    city TEXT,
    rating TEXT,
    cost TEXT,
    cuisine TEXT,
    lic_no TEXT,
    link TEXT,
    address TEXT,
    menu TEXT,
    rating_count_band TEXT,
    rating_count_lower_bound TEXT
);

CREATE TABLE IF NOT EXISTS public.stg_dim_menu (
    menu_id TEXT,
    r_id TEXT,
    f_id TEXT,
    cuisine TEXT,
    price TEXT
);

-- Personal contact and credential fields are intentionally not part of the
-- project staging schema.
CREATE TABLE IF NOT EXISTS public.stg_dim_users (
    user_id TEXT,
    name TEXT,
    age TEXT,
    gender TEXT,
    marital_status TEXT,
    occupation TEXT,
    monthly_income TEXT,
    educational_qualifications TEXT,
    family_size TEXT
);

CREATE TABLE IF NOT EXISTS public.stg_dim_reviews (
    review_id TEXT,
    order_id TEXT,
    user_id TEXT,
    restaurant_id TEXT,
    rating TEXT,
    comment TEXT,
    review_date TEXT
);

CREATE TABLE IF NOT EXISTS public.stg_fact_orders (
    order_id TEXT,
    order_timestamp TEXT,
    order_date TEXT,
    user_id TEXT,
    r_id TEXT,
    restaurant_city TEXT,
    cuisine TEXT,
    items_count TEXT,
    sales_qty TEXT,
    subtotal TEXT,
    discount TEXT,
    delivery_fee TEXT,
    gst TEXT,
    sales_amount TEXT,
    currency TEXT,
    payment_method TEXT,
    order_status TEXT,
    customer_rating TEXT,
    delivery_time_min TEXT
);

CREATE TABLE IF NOT EXISTS public.stg_fact_order_items (
    order_item_id TEXT,
    order_id TEXT,
    r_id TEXT,
    f_id TEXT,
    price TEXT,
    quantity TEXT,
    line_amount TEXT
);

-- Typed analytical dimensions.
CREATE TABLE IF NOT EXISTS public.zomato_dim_food (
    f_id TEXT PRIMARY KEY,
    item TEXT,
    veg_or_non_veg TEXT
);

CREATE TABLE IF NOT EXISTS public.zomato_dim_restaurants (
    id BIGINT PRIMARY KEY,
    name TEXT,
    city TEXT,
    rating NUMERIC(3,2),
    cost NUMERIC(14,2),
    cuisine TEXT,
    lic_no TEXT,
    link TEXT,
    address TEXT,
    rating_count_band TEXT,
    rating_count_lower_bound INTEGER
);

CREATE TABLE IF NOT EXISTS public.zomato_dim_users (
    user_id BIGINT PRIMARY KEY,
    age SMALLINT,
    gender TEXT,
    marital_status TEXT,
    occupation TEXT,
    monthly_income TEXT,
    educational_qualifications TEXT,
    family_size SMALLINT
);

CREATE TABLE IF NOT EXISTS public.zomato_dim_menu (
    menu_id TEXT NOT NULL,
    r_id BIGINT NOT NULL,
    f_id TEXT NOT NULL,
    cuisine TEXT,
    price NUMERIC(14,2),
    CONSTRAINT zomato_dim_menu_pk PRIMARY KEY (menu_id, f_id),
    CONSTRAINT zomato_dim_menu_restaurant_fk
        FOREIGN KEY (r_id) REFERENCES public.zomato_dim_restaurants (id),
    CONSTRAINT zomato_dim_menu_food_fk
        FOREIGN KEY (f_id) REFERENCES public.zomato_dim_food (f_id)
);

-- Typed analytical facts.
CREATE TABLE IF NOT EXISTS public.zomato_fact_orders (
    order_id BIGINT PRIMARY KEY,
    order_timestamp TIMESTAMP,
    order_date DATE,
    user_id BIGINT NOT NULL,
    r_id BIGINT NOT NULL,
    restaurant_city TEXT,
    cuisine TEXT,
    items_count INTEGER,
    sales_qty INTEGER,
    subtotal NUMERIC(14,2),
    discount NUMERIC(14,2),
    delivery_fee NUMERIC(14,2),
    gst NUMERIC(14,2),
    sales_amount NUMERIC(14,2),
    currency TEXT,
    payment_method TEXT,
    order_status TEXT,
    customer_rating NUMERIC(3,2),
    delivery_time_min INTEGER,
    CONSTRAINT zomato_fact_orders_user_fk
        FOREIGN KEY (user_id) REFERENCES public.zomato_dim_users (user_id),
    CONSTRAINT zomato_fact_orders_restaurant_fk
        FOREIGN KEY (r_id) REFERENCES public.zomato_dim_restaurants (id)
);

CREATE TABLE IF NOT EXISTS public.zomato_fact_order_items (
    order_item_id BIGINT PRIMARY KEY,
    order_id BIGINT NOT NULL,
    r_id BIGINT NOT NULL,
    f_id TEXT NOT NULL,
    price NUMERIC(14,2),
    quantity INTEGER,
    line_amount NUMERIC(14,2),
    CONSTRAINT zomato_fact_order_items_order_fk
        FOREIGN KEY (order_id) REFERENCES public.zomato_fact_orders (order_id),
    CONSTRAINT zomato_fact_order_items_restaurant_fk
        FOREIGN KEY (r_id) REFERENCES public.zomato_dim_restaurants (id),
    CONSTRAINT zomato_fact_order_items_food_fk
        FOREIGN KEY (f_id) REFERENCES public.zomato_dim_food (f_id)
);

CREATE TABLE IF NOT EXISTS public.zomato_fact_reviews (
    review_id BIGINT PRIMARY KEY,
    order_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    restaurant_id BIGINT NOT NULL,
    rating NUMERIC(3,2),
    review_date DATE,
    CONSTRAINT zomato_fact_reviews_order_fk
        FOREIGN KEY (order_id) REFERENCES public.zomato_fact_orders (order_id),
    CONSTRAINT zomato_fact_reviews_user_fk
        FOREIGN KEY (user_id) REFERENCES public.zomato_dim_users (user_id),
    CONSTRAINT zomato_fact_reviews_restaurant_fk
        FOREIGN KEY (restaurant_id) REFERENCES public.zomato_dim_restaurants (id)
);

COMMIT;
