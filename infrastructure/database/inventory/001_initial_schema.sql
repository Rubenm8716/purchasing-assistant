--
-- PostgreSQL database dump
--

\restrict yhQY1WxwvfebS3UOM8AXpEmCIFqngpdaQEgcv8SGgDGOXxT6UwHHU3vKMN24FMX

-- Dumped from database version 16.15 (Debian 16.15-1.pgdg13+2)
-- Dumped by pg_dump version 16.15 (Debian 16.15-1.pgdg13+2)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: inventory; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA inventory;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: inventory_items; Type: TABLE; Schema: inventory; Owner: -
--

CREATE TABLE inventory.inventory_items (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    source_inventory_id text,
    source_row_number integer,
    name text NOT NULL,
    category text,
    occasion text,
    colors text,
    size text,
    description text,
    quantity integer,
    quantity_raw text,
    price numeric(12,2),
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone,
    CONSTRAINT inventory_items_price_check CHECK ((price >= (0)::numeric)),
    CONSTRAINT inventory_items_quantity_check CHECK ((quantity >= 0)),
    CONSTRAINT inventory_items_source_row_number_check CHECK ((source_row_number >= 2))
);


--
-- Name: inventory_photos; Type: TABLE; Schema: inventory; Owner: -
--

CREATE TABLE inventory.inventory_photos (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    inventory_item_id uuid NOT NULL,
    drive_file_id text NOT NULL,
    source_url text NOT NULL,
    storage_path text,
    download_status text DEFAULT 'pending'::text NOT NULL,
    error_message text,
    display_order integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone,
    CONSTRAINT inventory_photos_check CHECK (((download_status <> 'downloaded'::text) OR (storage_path IS NOT NULL))),
    CONSTRAINT inventory_photos_display_order_check CHECK ((display_order >= 0)),
    CONSTRAINT inventory_photos_download_status_check CHECK ((download_status = ANY (ARRAY['pending'::text, 'downloaded'::text, 'failed'::text])))
);


--
-- Name: sync_history; Type: TABLE; Schema: inventory; Owner: -
--

CREATE TABLE inventory.sync_history (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    status text DEFAULT 'running'::text NOT NULL,
    source text NOT NULL,
    items_imported integer DEFAULT 0 NOT NULL,
    total_photo_links integer DEFAULT 0 NOT NULL,
    photos_downloaded integer DEFAULT 0 NOT NULL,
    photos_failed integer DEFAULT 0 NOT NULL,
    error_message text,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    CONSTRAINT sync_history_check CHECK ((completed_at >= started_at)),
    CONSTRAINT sync_history_items_imported_check CHECK ((items_imported >= 0)),
    CONSTRAINT sync_history_photos_downloaded_check CHECK ((photos_downloaded >= 0)),
    CONSTRAINT sync_history_photos_failed_check CHECK ((photos_failed >= 0)),
    CONSTRAINT sync_history_status_check CHECK ((status = ANY (ARRAY['running'::text, 'completed'::text, 'failed'::text]))),
    CONSTRAINT sync_history_total_photo_links_check CHECK ((total_photo_links >= 0))
);


--
-- Name: inventory_items inventory_items_pkey; Type: CONSTRAINT; Schema: inventory; Owner: -
--

ALTER TABLE ONLY inventory.inventory_items
    ADD CONSTRAINT inventory_items_pkey PRIMARY KEY (id);


--
-- Name: inventory_items inventory_items_source_inventory_id_key; Type: CONSTRAINT; Schema: inventory; Owner: -
--

ALTER TABLE ONLY inventory.inventory_items
    ADD CONSTRAINT inventory_items_source_inventory_id_key UNIQUE (source_inventory_id);


--
-- Name: inventory_photos inventory_photos_inventory_item_id_drive_file_id_key; Type: CONSTRAINT; Schema: inventory; Owner: -
--

ALTER TABLE ONLY inventory.inventory_photos
    ADD CONSTRAINT inventory_photos_inventory_item_id_drive_file_id_key UNIQUE (inventory_item_id, drive_file_id);


--
-- Name: inventory_photos inventory_photos_pkey; Type: CONSTRAINT; Schema: inventory; Owner: -
--

ALTER TABLE ONLY inventory.inventory_photos
    ADD CONSTRAINT inventory_photos_pkey PRIMARY KEY (id);


--
-- Name: sync_history sync_history_pkey; Type: CONSTRAINT; Schema: inventory; Owner: -
--

ALTER TABLE ONLY inventory.sync_history
    ADD CONSTRAINT sync_history_pkey PRIMARY KEY (id);


--
-- Name: inventory_photos inventory_photos_inventory_item_id_fkey; Type: FK CONSTRAINT; Schema: inventory; Owner: -
--

ALTER TABLE ONLY inventory.inventory_photos
    ADD CONSTRAINT inventory_photos_inventory_item_id_fkey FOREIGN KEY (inventory_item_id) REFERENCES inventory.inventory_items(id) ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--

\unrestrict yhQY1WxwvfebS3UOM8AXpEmCIFqngpdaQEgcv8SGgDGOXxT6UwHHU3vKMN24FMX
