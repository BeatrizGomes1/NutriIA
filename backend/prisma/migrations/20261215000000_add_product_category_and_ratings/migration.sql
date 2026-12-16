-- Additive migration: add product category and community ratings for hybrid recommendations.
ALTER TABLE products ADD COLUMN category VARCHAR(80);
CREATE INDEX products_category_idx ON products(category);

CREATE TABLE product_ratings (
    id UUID NOT NULL DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL,
    product_id UUID NOT NULL,
    rating SMALLINT NOT NULL CHECK (rating >= 1 AND rating <= 5),
    recommends BOOLEAN,
    created_at TIMESTAMPTZ(6) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ(6) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT product_ratings_pkey PRIMARY KEY (id),
    CONSTRAINT product_ratings_user_id_fkey FOREIGN KEY (user_id) REFERENCES user_profiles(id) ON DELETE CASCADE,
    CONSTRAINT product_ratings_product_id_fkey FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX product_ratings_user_id_product_id_key ON product_ratings(user_id, product_id);
CREATE INDEX product_ratings_product_id_idx ON product_ratings(product_id);
