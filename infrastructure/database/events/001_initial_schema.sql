--
-- PostgreSQL database dump
--

\restrict 0bv43UI0DV4cCaRn1wh0xsrybYn37joHWNIkggdhyQ6wwANrOlQMo4ZtWPs5m3f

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
-- Name: events; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA events;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: cart_items; Type: TABLE; Schema: events; Owner: -
--

CREATE TABLE events.cart_items (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    user_id uuid NOT NULL,
    inventory_item_id uuid NOT NULL,
    quantity integer DEFAULT 1 NOT NULL,
    notes text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT cart_items_quantity_check CHECK ((quantity > 0))
);


--
-- Name: event_activity; Type: TABLE; Schema: events; Owner: -
--

CREATE TABLE events.event_activity (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    event_id uuid NOT NULL,
    user_id uuid NOT NULL,
    action text NOT NULL,
    inventory_item_id uuid,
    previous_values jsonb,
    new_values jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT event_activity_action_check CHECK ((action = ANY (ARRAY['event_created'::text, 'event_updated'::text, 'status_changed'::text, 'item_added'::text, 'item_updated'::text, 'item_removed'::text, 'cart_finalized'::text, 'pull_sheet_finalized'::text])))
);


--
-- Name: event_items; Type: TABLE; Schema: events; Owner: -
--

CREATE TABLE events.event_items (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    event_id uuid NOT NULL,
    inventory_item_id uuid NOT NULL,
    quantity integer NOT NULL,
    notes text,
    added_by uuid NOT NULL,
    updated_by uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT event_items_quantity_check CHECK ((quantity > 0))
);


--
-- Name: events; Type: TABLE; Schema: events; Owner: -
--

CREATE TABLE events.events (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    name text NOT NULL,
    description text,
    location text,
    event_date date,
    pickup_date date,
    instructions text,
    status text DEFAULT 'draft'::text NOT NULL,
    created_by uuid NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT events_name_check CHECK ((length(btrim(name)) > 0)),
    CONSTRAINT events_status_check CHECK ((status = ANY (ARRAY['draft'::text, 'active'::text, 'completed'::text, 'cancelled'::text])))
);


--
-- Name: pull_sheet_items; Type: TABLE; Schema: events; Owner: -
--

CREATE TABLE events.pull_sheet_items (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    pull_sheet_id uuid NOT NULL,
    inventory_item_id uuid NOT NULL,
    item_name text NOT NULL,
    item_colors text,
    item_size text,
    item_description text,
    quantity integer NOT NULL,
    notes text,
    photo_storage_path text,
    display_order integer NOT NULL,
    CONSTRAINT pull_sheet_items_display_order_check CHECK ((display_order >= 0)),
    CONSTRAINT pull_sheet_items_item_name_check CHECK ((length(btrim(item_name)) > 0)),
    CONSTRAINT pull_sheet_items_quantity_check CHECK ((quantity > 0))
);


--
-- Name: pull_sheets; Type: TABLE; Schema: events; Owner: -
--

CREATE TABLE events.pull_sheets (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    event_id uuid NOT NULL,
    revision_number integer NOT NULL,
    event_name text NOT NULL,
    event_description text,
    event_location text,
    event_date date,
    pickup_date date,
    instructions text,
    finalized_by uuid NOT NULL,
    finalized_by_name text NOT NULL,
    finalized_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT pull_sheets_event_name_check CHECK ((length(btrim(event_name)) > 0)),
    CONSTRAINT pull_sheets_revision_number_check CHECK ((revision_number > 0))
);


--
-- Name: cart_items cart_items_pkey; Type: CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.cart_items
    ADD CONSTRAINT cart_items_pkey PRIMARY KEY (id);


--
-- Name: cart_items cart_items_user_id_inventory_item_id_key; Type: CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.cart_items
    ADD CONSTRAINT cart_items_user_id_inventory_item_id_key UNIQUE (user_id, inventory_item_id);


--
-- Name: event_activity event_activity_pkey; Type: CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.event_activity
    ADD CONSTRAINT event_activity_pkey PRIMARY KEY (id);


--
-- Name: event_items event_items_event_id_inventory_item_id_key; Type: CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.event_items
    ADD CONSTRAINT event_items_event_id_inventory_item_id_key UNIQUE (event_id, inventory_item_id);


--
-- Name: event_items event_items_pkey; Type: CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.event_items
    ADD CONSTRAINT event_items_pkey PRIMARY KEY (id);


--
-- Name: events events_pkey; Type: CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.events
    ADD CONSTRAINT events_pkey PRIMARY KEY (id);


--
-- Name: pull_sheet_items pull_sheet_items_pkey; Type: CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.pull_sheet_items
    ADD CONSTRAINT pull_sheet_items_pkey PRIMARY KEY (id);


--
-- Name: pull_sheet_items pull_sheet_items_pull_sheet_id_display_order_key; Type: CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.pull_sheet_items
    ADD CONSTRAINT pull_sheet_items_pull_sheet_id_display_order_key UNIQUE (pull_sheet_id, display_order);


--
-- Name: pull_sheet_items pull_sheet_items_pull_sheet_id_inventory_item_id_key; Type: CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.pull_sheet_items
    ADD CONSTRAINT pull_sheet_items_pull_sheet_id_inventory_item_id_key UNIQUE (pull_sheet_id, inventory_item_id);


--
-- Name: pull_sheets pull_sheets_event_id_revision_number_key; Type: CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.pull_sheets
    ADD CONSTRAINT pull_sheets_event_id_revision_number_key UNIQUE (event_id, revision_number);


--
-- Name: pull_sheets pull_sheets_pkey; Type: CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.pull_sheets
    ADD CONSTRAINT pull_sheets_pkey PRIMARY KEY (id);


--
-- Name: event_activity_event_id_created_at_idx; Type: INDEX; Schema: events; Owner: -
--

CREATE INDEX event_activity_event_id_created_at_idx ON events.event_activity USING btree (event_id, created_at DESC);


--
-- Name: cart_items cart_items_inventory_item_id_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.cart_items
    ADD CONSTRAINT cart_items_inventory_item_id_fkey FOREIGN KEY (inventory_item_id) REFERENCES inventory.inventory_items(id) ON DELETE RESTRICT;


--
-- Name: cart_items cart_items_user_id_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.cart_items
    ADD CONSTRAINT cart_items_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE RESTRICT;


--
-- Name: event_activity event_activity_event_id_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.event_activity
    ADD CONSTRAINT event_activity_event_id_fkey FOREIGN KEY (event_id) REFERENCES events.events(id) ON DELETE RESTRICT;


--
-- Name: event_activity event_activity_inventory_item_id_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.event_activity
    ADD CONSTRAINT event_activity_inventory_item_id_fkey FOREIGN KEY (inventory_item_id) REFERENCES inventory.inventory_items(id) ON DELETE RESTRICT;


--
-- Name: event_activity event_activity_user_id_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.event_activity
    ADD CONSTRAINT event_activity_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE RESTRICT;


--
-- Name: event_items event_items_added_by_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.event_items
    ADD CONSTRAINT event_items_added_by_fkey FOREIGN KEY (added_by) REFERENCES public.users(id) ON DELETE RESTRICT;


--
-- Name: event_items event_items_event_id_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.event_items
    ADD CONSTRAINT event_items_event_id_fkey FOREIGN KEY (event_id) REFERENCES events.events(id) ON DELETE RESTRICT;


--
-- Name: event_items event_items_inventory_item_id_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.event_items
    ADD CONSTRAINT event_items_inventory_item_id_fkey FOREIGN KEY (inventory_item_id) REFERENCES inventory.inventory_items(id) ON DELETE RESTRICT;


--
-- Name: event_items event_items_updated_by_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.event_items
    ADD CONSTRAINT event_items_updated_by_fkey FOREIGN KEY (updated_by) REFERENCES public.users(id) ON DELETE RESTRICT;


--
-- Name: events events_created_by_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.events
    ADD CONSTRAINT events_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.users(id) ON DELETE RESTRICT;


--
-- Name: pull_sheet_items pull_sheet_items_inventory_item_id_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.pull_sheet_items
    ADD CONSTRAINT pull_sheet_items_inventory_item_id_fkey FOREIGN KEY (inventory_item_id) REFERENCES inventory.inventory_items(id) ON DELETE RESTRICT;


--
-- Name: pull_sheet_items pull_sheet_items_pull_sheet_id_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.pull_sheet_items
    ADD CONSTRAINT pull_sheet_items_pull_sheet_id_fkey FOREIGN KEY (pull_sheet_id) REFERENCES events.pull_sheets(id) ON DELETE RESTRICT;


--
-- Name: pull_sheets pull_sheets_event_id_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.pull_sheets
    ADD CONSTRAINT pull_sheets_event_id_fkey FOREIGN KEY (event_id) REFERENCES events.events(id) ON DELETE RESTRICT;


--
-- Name: pull_sheets pull_sheets_finalized_by_fkey; Type: FK CONSTRAINT; Schema: events; Owner: -
--

ALTER TABLE ONLY events.pull_sheets
    ADD CONSTRAINT pull_sheets_finalized_by_fkey FOREIGN KEY (finalized_by) REFERENCES public.users(id) ON DELETE RESTRICT;


--
-- PostgreSQL database dump complete
--

\unrestrict 0bv43UI0DV4cCaRn1wh0xsrybYn37joHWNIkggdhyQ6wwANrOlQMo4ZtWPs5m3f

