-- Purchasing Assistant: inventory architecture expansion (PostgreSQL 16).
-- DEVELOPMENT ONLY. Execute with ON_ERROR_STOP inside one transaction.
-- No inventory/event rows are deleted, and no new catalog data is imported.

DO $$
BEGIN
    IF current_database() <> 'purchasing_inventory_dev' THEN
        RAISE EXCEPTION 'Wrong database: %. Expected purchasing_inventory_dev.', current_database();
    END IF;
END $$;

SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '120s';

-- Import lineage. The importer will preserve the original package separately
-- and store its source provenance and validation summary here.
CREATE TABLE inventory.inventory_import_batches (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    package_sha256 text NOT NULL UNIQUE CHECK (package_sha256 ~ '^[0-9a-f]{64}$'),
    schema_version text NOT NULL,
    source_name text NOT NULL,
    summary jsonb NOT NULL CHECK (jsonb_typeof(summary) = 'object'),
    provenance jsonb NOT NULL CHECK (jsonb_typeof(provenance) = 'object'),
    imported_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE inventory.product_families (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_key text UNIQUE,
    name text NOT NULL CHECK (btrim(name) <> ''),
    description text,
    review_status text NOT NULL DEFAULT 'proposed' CHECK (review_status IN ('proposed', 'confirmed')),
    is_active boolean NOT NULL DEFAULT true,
    source_proposal jsonb,
    import_batch_id uuid REFERENCES inventory.inventory_import_batches(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Preserve original item IDs, quantity, legacy category/price fields and FKs.
ALTER TABLE inventory.inventory_items
    ADD COLUMN record_kind text NOT NULL DEFAULT 'item',
    ADD COLUMN family_id uuid REFERENCES inventory.product_families(id) ON DELETE RESTRICT,
    ADD COLUMN variant_label text,
    ADD COLUMN dimensions jsonb,
    ADD COLUMN quantity_status text NOT NULL DEFAULT 'unknown',
    ADD COLUMN physical_stock_verified boolean NOT NULL DEFAULT false,
    ADD COLUMN stock_count_eligible boolean NOT NULL DEFAULT false,
    ADD COLUMN identity_status text NOT NULL DEFAULT 'single_source',
    ADD COLUMN identity_group_id text,
    ADD COLUMN stock_overlap_review boolean NOT NULL DEFAULT false,
    ADD COLUMN review_issues jsonb NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN attributes jsonb NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN source_proposal jsonb,
    ADD COLUMN import_batch_id uuid REFERENCES inventory.inventory_import_batches(id);

-- Existing test rows with quantities remain source-reported, never verified.
UPDATE inventory.inventory_items
SET quantity_status = 'source_reported'
WHERE quantity IS NOT NULL;

ALTER TABLE inventory.inventory_items
    ADD CONSTRAINT inventory_items_kind_check CHECK (record_kind IN ('item', 'rental_configuration')),
    ADD CONSTRAINT inventory_items_quantity_status_check CHECK (
        (quantity_status IN ('source_reported', 'employee_verified') AND quantity IS NOT NULL)
        OR (quantity_status IN ('unknown', 'conflict', 'possible_shared_stock') AND quantity IS NULL)
    ),
    ADD CONSTRAINT inventory_items_verified_stock_check CHECK (
        NOT physical_stock_verified OR (record_kind = 'item' AND quantity_status = 'employee_verified' AND quantity IS NOT NULL)
    ),
    ADD CONSTRAINT inventory_items_eligible_stock_check CHECK (
        NOT stock_count_eligible OR (physical_stock_verified AND NOT stock_overlap_review)
    ),
    ADD CONSTRAINT inventory_items_configuration_check CHECK (
        record_kind <> 'rental_configuration' OR
        (quantity IS NULL AND NOT physical_stock_verified AND NOT stock_count_eligible)
    ),
    ADD CONSTRAINT inventory_items_dimensions_shape_check CHECK (dimensions IS NULL OR jsonb_typeof(dimensions) = 'array'),
    ADD CONSTRAINT inventory_items_review_issues_shape_check CHECK (jsonb_typeof(review_issues) = 'array'),
    ADD CONSTRAINT inventory_items_attributes_shape_check CHECK (jsonb_typeof(attributes) = 'object');

CREATE INDEX idx_inventory_items_family ON inventory.inventory_items(family_id);
CREATE INDEX idx_inventory_items_kind_active ON inventory.inventory_items(record_kind, is_active);

-- Record kind is immutable in ordinary updates; a deliberate conversion would
-- require a separately reviewed migration. This prevents an existing event item
-- from being silently converted to a non-stock rental configuration.
CREATE FUNCTION inventory.prevent_record_kind_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.record_kind IS DISTINCT FROM OLD.record_kind THEN
        RAISE EXCEPTION 'Catalog record kind cannot be changed by an ordinary update';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER inventory_items_immutable_kind
BEFORE UPDATE OF record_kind ON inventory.inventory_items
FOR EACH ROW EXECUTE FUNCTION inventory.prevent_record_kind_change();

-- The existing warehouse workflow understands physical items only.
CREATE FUNCTION inventory.require_physical_event_item() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM inventory.inventory_items
        WHERE id = NEW.inventory_item_id AND record_kind = 'item'
    ) THEN
        RAISE EXCEPTION 'Only physical inventory items can be added to the current event/warehouse workflow';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER cart_items_physical_inventory_only
BEFORE INSERT OR UPDATE OF inventory_item_id ON events.cart_items
FOR EACH ROW EXECUTE FUNCTION inventory.require_physical_event_item();
CREATE TRIGGER event_items_physical_inventory_only
BEFORE INSERT OR UPDATE OF inventory_item_id ON events.event_items
FOR EACH ROW EXECUTE FUNCTION inventory.require_physical_event_item();
CREATE TRIGGER pull_sheet_items_physical_inventory_only
BEFORE INSERT OR UPDATE OF inventory_item_id ON events.pull_sheet_items
FOR EACH ROW EXECUTE FUNCTION inventory.require_physical_event_item();

-- Hierarchical categories: sibling uniqueness, including root categories.
-- Existing categories remain roots. The importer must validate full acyclicity.
ALTER TABLE inventory.categories
    ADD COLUMN parent_id uuid REFERENCES inventory.categories(id) ON DELETE RESTRICT,
    ADD COLUMN source_key text UNIQUE,
    ADD COLUMN source_labels jsonb NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN import_batch_id uuid REFERENCES inventory.inventory_import_batches(id),
    ADD CONSTRAINT categories_not_self_parent CHECK (parent_id IS DISTINCT FROM id),
    ADD CONSTRAINT categories_source_labels_shape_check CHECK (jsonb_typeof(source_labels) = 'array');
ALTER TABLE inventory.categories DROP CONSTRAINT categories_name_key;
CREATE UNIQUE INDEX uq_categories_sibling_name
    ON inventory.categories(parent_id, lower(btrim(name))) NULLS NOT DISTINCT;
-- Existing inventory_item_categories table already handles many-to-many links.

-- Pricing belongs to either a catalog item/configuration or a product family.
-- Separate foreign keys avoid unenforced polymorphic owner IDs.
CREATE TABLE inventory.inventory_pricing (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_key text UNIQUE,
    inventory_item_id uuid REFERENCES inventory.inventory_items(id) ON DELETE RESTRICT,
    family_id uuid REFERENCES inventory.product_families(id) ON DELETE RESTRICT,
    amount numeric(12,2) CHECK (amount >= 0),
    price_type text NOT NULL CHECK (btrim(price_type) <> ''),
    event_type text,
    pricing_kind text NOT NULL CHECK (btrim(pricing_kind) <> ''),
    pricing_unit text,
    pricing_notes text,
    delivery_travel_hours_min numeric CHECK (delivery_travel_hours_min >= 0),
    status text NOT NULL DEFAULT 'reference_only' CHECK (status IN ('reference_only', 'listed_unverified')),
    review_flags jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(review_flags) = 'array'),
    quote_enabled boolean NOT NULL DEFAULT false CHECK (NOT quote_enabled),
    is_active boolean NOT NULL DEFAULT true,
    source_proposal jsonb,
    import_batch_id uuid REFERENCES inventory.inventory_import_batches(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(inventory_item_id, family_id) = 1)
);
CREATE INDEX idx_inventory_pricing_item ON inventory.inventory_pricing(inventory_item_id);
CREATE INDEX idx_inventory_pricing_family ON inventory.inventory_pricing(family_id);

-- One physical storage object can have multiple Drive origins and item links.
CREATE TABLE inventory.media_assets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    storage_key text NOT NULL UNIQUE CHECK (
        btrim(storage_key) <> '' AND left(storage_key, 1) <> '/'
        AND position(chr(92) in storage_key) = 0
        AND NOT (string_to_array(storage_key, '/') && ARRAY['', '.', '..'])
    ),
    sha256 text NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    size_bytes bigint NOT NULL CHECK (size_bytes > 0),
    mime_type text NOT NULL,
    asset_type text NOT NULL CHECK (btrim(asset_type) <> ''),
    bytes_verified_at timestamptz,
    import_batch_id uuid REFERENCES inventory.inventory_import_batches(id),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE inventory.media_source_mappings (
    source_drive_id text PRIMARY KEY,
    asset_id uuid NOT NULL REFERENCES inventory.media_assets(id) ON DELETE RESTRICT,
    original_filename text NOT NULL,
    source_metadata jsonb,
    import_batch_id uuid REFERENCES inventory.inventory_import_batches(id),
    UNIQUE (source_drive_id, asset_id)
);
CREATE INDEX idx_media_source_mappings_asset ON inventory.media_source_mappings(asset_id);

-- Preserve unresolved source links even when no asset was downloaded. Manual
-- associations allow employees to add photos without requiring a Drive link.
CREATE TABLE inventory.media_associations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    inventory_item_id uuid REFERENCES inventory.inventory_items(id) ON DELETE RESTRICT,
    family_id uuid REFERENCES inventory.product_families(id) ON DELETE RESTRICT,
    reference_id text,
    mapped_field text NOT NULL CHECK (btrim(mapped_field) <> ''),
    status text NOT NULL CHECK (status IN ('direct_photo_proposal', 'review_required', 'no_local_asset', 'manual')),
    review_flags jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(review_flags) = 'array'),
    source_proposal jsonb,
    import_batch_id uuid REFERENCES inventory.inventory_import_batches(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (num_nonnulls(inventory_item_id, family_id) = 1),
    CHECK (status = 'manual' OR reference_id IS NOT NULL)
);
CREATE INDEX idx_media_associations_item ON inventory.media_associations(inventory_item_id);
CREATE INDEX idx_media_associations_family ON inventory.media_associations(family_id);

-- Owner is inherited from the association, avoiding duplicated owner IDs.
CREATE TABLE inventory.media_asset_links (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    association_id uuid NOT NULL REFERENCES inventory.media_associations(id) ON DELETE RESTRICT,
    asset_id uuid NOT NULL REFERENCES inventory.media_assets(id) ON DELETE RESTRICT,
    source_drive_id text,
    original_filename text,
    role text NOT NULL CHECK (btrim(role) <> ''),
    status text NOT NULL DEFAULT 'review_only' CHECK (status IN ('display_provisional', 'review_only', 'display_confirmed', 'hidden')),
    association_verified boolean NOT NULL DEFAULT false,
    display_order integer NOT NULL DEFAULT 0 CHECK (display_order >= 0),
    source_proposal jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (source_drive_id, asset_id) REFERENCES inventory.media_source_mappings(source_drive_id, asset_id),
    CHECK (status NOT IN ('display_provisional', 'display_confirmed') OR role = 'product_photo'),
    CHECK (status <> 'display_confirmed' OR association_verified)
);
CREATE INDEX idx_media_asset_links_association ON inventory.media_asset_links(association_id);
CREATE INDEX idx_media_asset_links_asset ON inventory.media_asset_links(asset_id);

-- Keep the existing read API and pull-sheet photo path working during the
-- transition. The importer will populate compatibility photo rows only for
-- allowed provisional display links, not for review-only links or documents.
ALTER TABLE inventory.inventory_photos
    ADD COLUMN asset_link_id uuid UNIQUE REFERENCES inventory.media_asset_links(id) ON DELETE RESTRICT;

CREATE TABLE inventory.seasons (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL CHECK (btrim(name) <> ''),
    is_active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_inventory_season_name ON inventory.seasons(lower(btrim(name)));
CREATE TABLE inventory.inventory_item_seasons (
    inventory_item_id uuid NOT NULL REFERENCES inventory.inventory_items(id) ON DELETE CASCADE,
    season_id uuid NOT NULL REFERENCES inventory.seasons(id) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (inventory_item_id, season_id)
);
CREATE INDEX idx_inventory_item_seasons_season ON inventory.inventory_item_seasons(season_id);

-- Audit storage only; the application must write audit entries atomically with
-- authorized edits. No employee-edit endpoints or approvals are added here.
CREATE TABLE inventory.inventory_audit_history (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_user_id uuid NOT NULL REFERENCES public.users(id) ON DELETE RESTRICT,
    entity_type text NOT NULL CHECK (btrim(entity_type) <> ''),
    entity_id uuid NOT NULL,
    action text NOT NULL CHECK (action IN ('create', 'update', 'archive', 'restore', 'delete')),
    previous_values jsonb,
    new_values jsonb,
    reason text,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (previous_values IS NOT NULL OR new_values IS NOT NULL)
);
CREATE INDEX idx_inventory_audit_entity ON inventory.inventory_audit_history(entity_type, entity_id, created_at DESC);
CREATE INDEX idx_inventory_audit_actor ON inventory.inventory_audit_history(actor_user_id, created_at DESC);

-- Do not enable employee mutations, automatic quoting, or the new stock
-- calculation until the API layer has been implemented and tested.
