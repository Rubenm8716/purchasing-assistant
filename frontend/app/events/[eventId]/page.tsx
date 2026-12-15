"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";

import { useAuth } from "../../../context/AuthContext";

import InventoryPhoto from "../../../components/InventoryPhoto";

type EventStatus = "draft" | "active" | "completed" | "cancelled";

type EventDetails = {
    id: string;
    name: string;
    description: string | null;
    location: string | null;
    delivery_date: string | null;
    event_date: string | null;
    pickup_date: string | null;
    instructions: string | null;
    status: EventStatus;
    created_by: string;
    created_by_name: string;
    created_at: string;
    updated_at: string;
    item_count: number;
};

type EventItem = {
    id: string;
    inventory_item_id: string;
    name: string;
    colors: string | null;
    size: string | null;
    description: string | null;
    quantity: number;
    notes: string | null;
    preview_photo_id: string | null;
    added_by_name: string;
    updated_by_name: string;
    created_at: string;
    updated_at: string;
};

type EventItemsResponse = {
    event_id: string;
    total_items: number;
    total_quantity: number;
    items: EventItem[];
};

const STATUS_STYLES: Record<EventStatus, string> = {
    draft: "bg-zinc-800 text-gray-300",
    active: "bg-green-950 text-green-400",
    completed: "bg-blue-950 text-blue-400",
    cancelled: "bg-red-950 text-red-400",
};

function formatDate(date: string | null) {
    if (!date) return "Not scheduled";

    return new Date(`${date}T00:00:00`).toLocaleDateString(
        "en-US",
        {
            month: "short",
            day: "numeric",
            year: "numeric",
        }
    );
}

function formatTimestamp(timestamp: string) {
    return new Date(timestamp).toLocaleString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
        hour: "numeric",
        minute: "2-digit",
        timeZone: "America/Chicago",
    });
}

function EventDetailsContent() {
    const { user, loading: authLoading } = useAuth();
    const router = useRouter();
    const { eventId } = useParams<{ eventId: string }>();

    // Event state
    const [event, setEvent] = useState<EventDetails | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [refreshKey, setRefreshKey] = useState(0);

    // Assigned inventory state
    const [eventItems, setEventItems] =
        useState<EventItem[]>([]);

    const [totalQuantity, setTotalQuantity] = useState(0);

    const [itemsLoading, setItemsLoading] = useState(true);
    const [itemsError, setItemsError] = useState("");
    const [itemsRefreshKey, setItemsRefreshKey] = useState(0);

    // Verify authentication
    useEffect(() => {
        if (authLoading) return;

        if (!user) {
            router.replace("/login");
        } else if (user.must_change_password) {
            router.replace("/change-password");
        }
    }, [authLoading, user, router]);

    // Retrieve event information
    useEffect(() => {
        if (
            authLoading ||
            !user ||
            user.must_change_password ||
            !eventId
        ) {
            return;
        }

        const controller = new AbortController();

        async function loadEvent() {
            try {
                setLoading(true);
                setError("");

                const response = await fetch(
                    `http://localhost:8000/events/${eventId}`,
                    {
                        credentials: "include",
                        signal: controller.signal,
                    }
                );

                if (!response.ok) {
                    const data = await response.json().catch(() => null);

                    throw new Error(
                        typeof data?.detail === "string"
                            ? data.detail
                            : `Failed to retrieve event: ${response.status}`
                    );
                }

                const data: EventDetails = await response.json();

                if (!controller.signal.aborted) {
                    setEvent(data);
                }

            } catch (err) {
                if (!controller.signal.aborted) {
                    setEvent(null);

                    setError(
                        err instanceof Error
                            ? err.message
                            : "Failed to load event."
                    );
                }

            } finally {
                if (!controller.signal.aborted) {
                    setLoading(false);
                }
            }
        }

        void loadEvent();

        return () => controller.abort();

    }, [authLoading, user, eventId, refreshKey]);

// Retrieve inventory assigned to the event
useEffect(() => {
    if (
        authLoading ||
        !user ||
        user.must_change_password ||
        !eventId
    ) {
        return;
    }

    const controller = new AbortController();

    async function loadEventItems() {
        try {
            setItemsLoading(true);
            setItemsError("");
            setEventItems([]);
            setTotalQuantity(0);

            const response = await fetch(
                `http://localhost:8000/events/${eventId}/items`,
                {
                    credentials: "include",
                    signal: controller.signal,
                }
            );

            if (!response.ok) {
                const data = await response.json().catch(() => null);

                throw new Error(
                    typeof data?.detail === "string"
                        ? data.detail
                        : `Failed to retrieve inventory: ${response.status}`
                );
            }

            const data: EventItemsResponse =
                await response.json();

            if (controller.signal.aborted) return;

            setEventItems(data.items);
            setTotalQuantity(data.total_quantity);

        } catch (err) {
            if (!controller.signal.aborted) {
                setItemsError(
                    err instanceof Error
                        ? err.message
                        : "Failed to retrieve assigned inventory."
                );
            }

        } finally {
            if (!controller.signal.aborted) {
                setItemsLoading(false);
            }
        }
    }

    void loadEventItems();

    return () => controller.abort();

}, [authLoading, user, eventId, itemsRefreshKey]);

    

    if (authLoading || !user || user.must_change_password) {
        return <p className="p-8">Checking access...</p>;
    }

    return (
        <div className="mx-auto w-full max-w-7xl px-6 py-10">

            {/* Back navigation */}
            <Link
                href="/events"
                className="text-sm text-gray-400 hover:text-white"
            >
                ← Back to Events
            </Link>

            {/* Loading state */}
            {loading && (
                <p className="mt-8 text-gray-400">
                    Loading event...
                </p>
            )}

            {/* Error state */}
            {!loading && error && (
                <div
                    role="alert"
                    className="mt-6 rounded-lg border border-red-900 bg-red-950/30 p-4"
                >
                    <p className="text-sm text-red-400">
                        {error}
                    </p>

                    <button
                        type="button"
                        onClick={() =>
                            setRefreshKey((key) => key + 1)
                        }
                        className="mt-2 text-sm text-gray-300 underline"
                    >
                        Try Again
                    </button>
                </div>
            )}

            {/* Event details */}
            {!loading && !error && event && (
                <>

                    {/* Event heading */}
                    <div className="mt-6 flex flex-wrap items-start justify-between gap-4">

                        <div className="min-w-0">

                            <div className="flex flex-wrap items-center gap-3">

                                <h1 className="break-words text-3xl font-semibold">
                                    {event.name}
                                </h1>

                                <span
                                    className={`rounded-full px-3 py-1 text-xs font-medium capitalize ${
                                        STATUS_STYLES[event.status]
                                    }`}
                                >
                                    {event.status}
                                </span>

                            </div>

                            <p className="mt-2 text-sm text-gray-400">
                                Created by {event.created_by_name}
                            </p>
                        </div>

                        <Link
                            href={`/events/${eventId}/edit`}
                            className="rounded-lg border border-gray-700 px-5 py-3 text-sm font-medium text-gray-300 hover:bg-zinc-800"
                        >
                            Edit Event
                        </Link>

                    </div>                    

                    {/* Event overview */}
                    <div className="mt-8 grid grid-cols-1 gap-6 xl:grid-cols-3">

                        {/* Event information */}
                        <div className="rounded-xl border border-gray-800 bg-zinc-950 p-6 xl:col-span-2">

                            <h2 className="text-xl font-semibold">
                                Event Information
                            </h2>

                            <div className="mt-6">

                                <p className="text-sm text-gray-500">
                                    Description
                                </p>

                                <p className="mt-2 whitespace-pre-wrap break-words text-sm text-gray-300">
                                    {event.description || "No description provided."}
                                </p>

                            </div>

                            {/* Event scheduling */}
                            <div className="mt-6 grid grid-cols-1 gap-5 border-t border-gray-800 pt-6 sm:grid-cols-3">

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Delivery Date
                                    </p>

                                    <p className="mt-2 text-sm">
                                        {formatDate(event.delivery_date)}
                                    </p>
                                </div>

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Event Date
                                    </p>

                                    <p className="mt-2 text-sm">
                                        {formatDate(event.event_date)}
                                    </p>
                                </div>

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Pickup Date
                                    </p>

                                    <p className="mt-2 text-sm">
                                        {formatDate(event.pickup_date)}
                                    </p>
                                </div>

                            </div>

                            {/* Location */}
                            <div className="mt-6 border-t border-gray-800 pt-6">

                                <p className="text-sm text-gray-500">
                                    Location
                                </p>

                                <p className="mt-2 whitespace-pre-wrap break-words text-sm">
                                    {event.location || "Not specified"}
                                </p>

                            </div>

                        </div>

                        {/* Event summary */}
                        <div className="rounded-xl border border-gray-800 bg-zinc-950 p-6">

                            <h2 className="text-xl font-semibold">
                                Event Summary
                            </h2>

                            <div className="mt-6">

                                <p className="text-sm text-gray-500">
                                    Assigned Inventory Items
                                </p>

                                <p className="mt-2 text-3xl font-semibold">
                                    {event.item_count}
                                </p>

                            </div>

                            <div className="mt-6 space-y-5 border-t border-gray-800 pt-6">

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Created By
                                    </p>

                                    <p className="mt-1 text-sm">
                                        {event.created_by_name}
                                    </p>
                                </div>

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Created At
                                    </p>

                                    <p className="mt-1 text-sm">
                                        {formatTimestamp(event.created_at)}
                                    </p>
                                </div>

                                <div>
                                    <p className="text-sm text-gray-500">
                                        Last Updated
                                    </p>

                                    <p className="mt-1 text-sm">
                                        {formatTimestamp(event.updated_at)}
                                    </p>
                                </div>

                            </div>

                        </div>

                    </div>

                    {/* Warehouse instructions */}
                    <div className="mt-6 rounded-xl border border-gray-800 bg-zinc-950 p-6">

                        <h2 className="text-xl font-semibold">
                            Warehouse Instructions
                        </h2>

                        <p className="mt-4 whitespace-pre-wrap break-words text-sm text-gray-300">
                            {event.instructions || "No warehouse instructions provided."}
                        </p>

                    </div>
                    {/* Assigned inventory */}
                    <section className="mt-6 rounded-xl border border-gray-800 bg-zinc-950 p-6">

                        {/* Section heading */}
                        <div className="flex flex-wrap items-center justify-between gap-4">

                            <h2 className="text-xl font-semibold">
                                Assigned Inventory
                            </h2>

                            {!itemsLoading && !itemsError && (
                                <p className="text-sm text-gray-400">
                                    {eventItems.length} unique items
                                    {" · "}
                                    {totalQuantity} total quantity
                                </p>
                            )}

                        </div>

                        {/* Loading state */}
                        {itemsLoading && (
                            <p className="mt-6 text-sm text-gray-400">
                                Loading assigned inventory...
                            </p>
                        )}

                        {/* Error state */}
                        {!itemsLoading && itemsError && (
                            <div
                                role="alert"
                                className="mt-6 rounded-lg border border-red-900 bg-red-950/30 p-4"
                            >
                                <p className="text-sm text-red-400">
                                    {itemsError}
                                </p>

                                <button
                                    type="button"
                                    onClick={() =>
                                        setItemsRefreshKey((key) => key + 1)
                                    }
                                    className="mt-2 text-sm text-gray-300 underline"
                                >
                                    Try Again
                                </button>
                            </div>
                        )}

                        {/* Empty state */}
                        {!itemsLoading &&
                            !itemsError &&
                            eventItems.length === 0 && (
                                <div className="mt-6 rounded-lg border border-dashed border-gray-800 p-8 text-center">

                                    <p className="text-sm text-gray-400">
                                        No inventory has been assigned to this event.
                                    </p>

                                    <Link
                                        href="/inventory"
                                        className="mt-4 inline-block rounded-lg border border-gray-700 px-4 py-2 text-sm hover:bg-zinc-800"
                                    >
                                        Browse Inventory
                                    </Link>

                                </div>
                            )}

                        {/* Assigned item list */}
                        {!itemsLoading &&
                            !itemsError &&
                            eventItems.length > 0 && (
                                <div className="mt-6 space-y-4">

                                    {eventItems.map((item) => (
                                        <div
                                            key={item.id}
                                            className="rounded-xl border border-gray-800 p-5"
                                        >

                                            {/* Item overview */}
                                            <div className="flex flex-wrap items-start gap-5">

                                                {/* Item photo */}
                                                <Link
                                                    href={`/inventory/${item.inventory_item_id}`}
                                                    className="w-32 shrink-0 overflow-hidden rounded-lg border border-gray-800"
                                                >
                                                    <InventoryPhoto
                                                        photoId={item.preview_photo_id}
                                                        itemName={item.name}
                                                    />
                                                </Link>

                                                {/* Item information */}
                                                <div className="min-w-0 flex-1">

                                                    <Link
                                                        href={`/inventory/${item.inventory_item_id}`}
                                                        className="break-words text-lg font-semibold hover:underline"
                                                    >
                                                        {item.name}
                                                    </Link>

                                                    <p className="mt-2 text-sm text-gray-400">
                                                        Color: {item.colors || "Unknown"}
                                                    </p>

                                                    <p className="mt-1 text-sm text-gray-400">
                                                        Size: {item.size || "Not specified"}
                                                    </p>

                                                </div>

                                                {/* Assigned quantity */}
                                                <div className="min-w-20 text-center">

                                                    <p className="text-sm text-gray-500">
                                                        Quantity
                                                    </p>

                                                    <p className="mt-2 text-2xl font-semibold">
                                                        {item.quantity}
                                                    </p>

                                                </div>

                                            </div>

                                            {/* Item notes */}
                                            <div className="mt-5 border-t border-gray-800 pt-5">

                                                <p className="text-sm text-gray-500">
                                                    Item Notes
                                                </p>

                                                <p className="mt-2 whitespace-pre-wrap break-words text-sm text-gray-300">
                                                    {item.notes || "No notes provided."}
                                                </p>

                                            </div>

                                        </div>
                                    ))}

                                </div>
                            )}

                    </section>
                </>
            )}

        </div>
    );
}
export default function EventDetailsPage() {
    return (
        <Suspense fallback={<p className="p-8">Loading event...</p>}>
            <EventDetailsContent />
        </Suspense>
    );
}