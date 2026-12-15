"use client";

import {
    Suspense,
    useEffect,
    useRef,
    useState,
    type FormEvent,
} from "react";

import { useRouter, useSearchParams } from "next/navigation";

import Link from "next/link";

import { useAuth } from "../../../context/AuthContext";

const INPUT_STYLE =
    "mt-2 w-full rounded-lg border border-gray-700 bg-zinc-900 px-4 py-3 text-sm disabled:opacity-50";

const LABEL_STYLE = "text-sm text-gray-400";

function NewEventContent() {
    const { user, loading: authLoading } = useAuth();
    const router = useRouter();
    const searchParams = useSearchParams();

    // Determine where the user started event creation
    const fromCart = searchParams.get("from") === "cart";

    const returnPath = fromCart
        ? "/cart/assign"
        : "/events";

    // Event form state
    const [name, setName] = useState("");
    const [description, setDescription] = useState("");

    const [location, setLocation] = useState("");
    const [deliveryDate, setDeliveryDate] = useState("");
    const [eventDate, setEventDate] = useState("");
    const [pickupDate, setPickupDate] = useState("");

    const [instructions, setInstructions] = useState("");

    // Submission state
    const [submitting, setSubmitting] = useState(false);
    const [error, setError] = useState("");

    const submittingRef = useRef(false);

    // Verify authentication
    useEffect(() => {
        if (authLoading) return;

        if (!user) {
            router.replace("/login");
        } else if (user.must_change_password) {
            router.replace("/change-password");
        }
    }, [authLoading, user, router]);

    // Create event
    async function handleSubmit(e: FormEvent<HTMLFormElement>) {
        e.preventDefault();

        if (submittingRef.current) return;

        setError("");

        if (!name.trim()) {
            setError("Event name is required.");
            return;
        }

        if (
            deliveryDate &&
            eventDate &&
            deliveryDate > eventDate
        ) {
            setError(
                "Delivery date cannot be after the event date."
            );
            return;
        }

        if (
            eventDate &&
            pickupDate &&
            pickupDate < eventDate
        ) {
            setError(
                "Pickup date cannot be before the event date."
            );
            return;
        }

        if (
            deliveryDate &&
            pickupDate &&
            pickupDate < deliveryDate
        ) {
            setError(
                "Pickup date cannot be before the delivery date."
            );
            return;
        }

        submittingRef.current = true;
        setSubmitting(true);

        try {
            const response = await fetch(
                "http://localhost:8000/events",
                {
                    method: "POST",
                    credentials: "include",
                    headers: {
                        "Content-Type": "application/json",
                    },
                    body: JSON.stringify({
                        name: name.trim(),
                        description: description.trim() || null,
                        location: location.trim() || null,
                        delivery_date: deliveryDate || null,
                        event_date: eventDate || null,
                        pickup_date: pickupDate || null,
                        instructions: instructions.trim() || null,
                    }),
                }
            );

            if (!response.ok) {
                const data = await response.json().catch(() => null);

                throw new Error(
                    typeof data?.detail === "string"
                        ? data.detail
                        : `Failed to create event: ${response.status}`
                );
            }

            // Return to the appropriate workflow
            if (fromCart) {
                const createdEvent: { id: string } = await response.json();

                router.replace(
                    `/cart/assign?eventId=${encodeURIComponent(createdEvent.id)}`
                );
            } else {
                router.replace("/events");
            }

        } catch (err) {
            setError(
                err instanceof Error
                    ? err.message
                    : "Failed to create event."
            );

            submittingRef.current = false;
            setSubmitting(false);
        }
    }

    if (authLoading || !user || user.must_change_password) {
        return <p className="p-8">Checking access...</p>;
    }

    return (
        <div className="mx-auto w-full max-w-4xl px-6 py-10">

            {/* Back navigation */}
            <Link
                href={returnPath}
                className="text-sm text-gray-400 hover:text-white"
            >
                {fromCart
                    ? "← Back to Assignment"
                    : "← Back to Events"}
            </Link>

            {/* Page heading */}
            <div className="mt-6">
                <h1 className="text-3xl font-semibold">
                    Create Event
                </h1>
                <p className="mt-2 text-gray-400">
                    {fromCart
                        ? "Create a new event for the inventory in your cart."
                        : "Enter the event information and warehouse requirements."}
                </p>
            </div>

            <form
                onSubmit={handleSubmit}
                className="mt-8 space-y-6"
            >

                {/* Event information */}
                <div className="rounded-xl border border-gray-800 bg-zinc-950 p-6">

                    <h2 className="text-xl font-semibold">
                        Event Information
                    </h2>

                    <div className="mt-6 space-y-5">

                        {/* Event name */}
                        <div>
                            <label
                                htmlFor="event-name"
                                className={LABEL_STYLE}
                            >
                                Event Name *
                            </label>

                            <input
                                id="event-name"
                                type="text"
                                value={name}
                                onChange={(e) =>
                                    setName(e.target.value)
                                }
                                placeholder="Enter event name"
                                maxLength={200}
                                required
                                disabled={submitting}
                                className={INPUT_STYLE}
                            />
                        </div>

                        {/* Description */}
                        <div>
                            <label
                                htmlFor="event-description"
                                className={LABEL_STYLE}
                            >
                                Description
                            </label>

                            <textarea
                                id="event-description"
                                value={description}
                                onChange={(e) =>
                                    setDescription(e.target.value)
                                }
                                placeholder="Brief description of the event..."
                                maxLength={5000}
                                rows={4}
                                disabled={submitting}
                                className={INPUT_STYLE}
                            />
                        </div>

                        {/* Location */}
                        <div>
                            <label
                                htmlFor="event-location"
                                className={LABEL_STYLE}
                            >
                                Location
                            </label>

                            <input
                                id="event-location"
                                type="text"
                                value={location}
                                onChange={(e) =>
                                    setLocation(e.target.value)
                                }
                                placeholder="Event address or venue"
                                maxLength={500}
                                disabled={submitting}
                                className={INPUT_STYLE}
                            />
                        </div>
                        {/* Delivery, event, and pickup dates */}
                        <div className="grid grid-cols-1 gap-5 sm:grid-cols-3">

                            <div>
                                <label
                                    htmlFor="delivery-date"
                                    className={LABEL_STYLE}
                                >
                                    Delivery Date
                                </label>

                                <input
                                    id="delivery-date"
                                    type="date"
                                    value={deliveryDate}
                                    max={eventDate || pickupDate || undefined}
                                    onChange={(e) =>
                                        setDeliveryDate(e.target.value)
                                    }
                                    disabled={submitting}
                                    className={`${INPUT_STYLE} scheme-dark`}
                                />
                            </div>

                            <div>
                                <label
                                    htmlFor="event-date"
                                    className={LABEL_STYLE}
                                >
                                    Event Date
                                </label>

                                <input
                                    id="event-date"
                                    type="date"
                                    value={eventDate}
                                    min={deliveryDate || undefined}
                                    max={pickupDate || undefined}
                                    onChange={(e) =>
                                        setEventDate(e.target.value)
                                    }
                                    disabled={submitting}
                                    className={`${INPUT_STYLE} scheme-dark`}
                                />
                            </div>

                            <div>
                                <label
                                    htmlFor="pickup-date"
                                    className={LABEL_STYLE}
                                >
                                    Pickup Date
                                </label>

                                <input
                                    id="pickup-date"
                                    type="date"
                                    value={pickupDate}
                                    min={eventDate || deliveryDate || undefined}
                                    onChange={(e) =>
                                        setPickupDate(e.target.value)
                                    }
                                    disabled={submitting}
                                    className={`${INPUT_STYLE} scheme-dark`}
                                />
                            </div>

                        </div>

                    </div>

                </div>

                {/* Warehouse instructions */}
                <div className="rounded-xl border border-gray-800 bg-zinc-950 p-6">

                    <h2 className="text-xl font-semibold">
                        Warehouse Instructions
                    </h2>

                    <p className="mt-2 text-sm text-gray-400">
                        General instructions for preparing inventory
                        for this event.
                    </p>

                    <textarea
                        aria-label="Warehouse instructions"
                        value={instructions}
                        onChange={(e) =>
                            setInstructions(e.target.value)
                        }
                        placeholder="Special preparation, packaging, or pickup instructions..."
                        maxLength={5000}
                        rows={5}
                        disabled={submitting}
                        className={INPUT_STYLE}
                    />

                </div>

                {/* Submission error */}
                {error && (
                    <div
                        role="alert"
                        className="rounded-lg border border-red-900 bg-red-950/30 p-4"
                    >
                        <p className="text-sm text-red-400">
                            {error}
                        </p>
                    </div>
                )}

                {/* Form actions */}
                <div className="flex flex-wrap items-center justify-between gap-4">

                    <p className="text-sm text-gray-500">
                        New events are created with Draft status.
                    </p>

                    <div className="flex items-center gap-3">

                        <button
                            type="button"
                            disabled={submitting}
                            onClick={() => router.push(returnPath)}
                            className="rounded-lg border border-gray-700 px-5 py-3 text-sm text-gray-300 hover:bg-zinc-800 disabled:opacity-50"
                        >
                            Cancel
                        </button>

                        <button
                            type="submit"
                            disabled={submitting || !name.trim()}
                            className="rounded-lg bg-white px-5 py-3 text-sm font-medium text-black hover:bg-gray-200 disabled:opacity-50"
                        >
                            {submitting
                                ? "Creating Event..."
                                : "Create Event"}
                        </button>

                    </div>

                </div>

            </form>

        </div>
    );
}
export default function NewEventPage() {
    return (
        <Suspense
            fallback={
                <p className="p-8">
                    Loading event form...
                </p>
            }
        >
            <NewEventContent />
        </Suspense>
    );
}