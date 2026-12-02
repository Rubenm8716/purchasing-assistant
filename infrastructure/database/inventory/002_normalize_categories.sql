BEGIN;

-- Store individual inventory categories
CREATE TABLE inventory.categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    name TEXT NOT NULL UNIQUE,

    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT categories_name_check
        CHECK (TRIM(name) <> '')
);


-- Establish many-to-many relationships
CREATE TABLE inventory.inventory_item_categories (
    inventory_item_id UUID NOT NULL,

    category_id UUID NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (inventory_item_id, category_id),

    FOREIGN KEY (inventory_item_id)
        REFERENCES inventory.inventory_items(id)
        ON DELETE CASCADE,

    FOREIGN KEY (category_id)
        REFERENCES inventory.categories(id)
        ON DELETE RESTRICT
);


-- Optimize filtering inventory by category
CREATE INDEX idx_inventory_item_categories_category_id
    ON inventory.inventory_item_categories(category_id);

COMMIT;