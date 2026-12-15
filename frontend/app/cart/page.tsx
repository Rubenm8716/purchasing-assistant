"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";

import { useAuth } from "../../context/AuthContext";
import { useCart, type CartItem } from "../../context/CartContext";
import InventoryPhoto from "../../components/InventoryPhoto";

function CartItemCard({ item }: { item: CartItem }) {
    const { updateItem, removeItem, updating } = useCart();

    const [notes, setNotes] = useState(item.notes ?? "");
    const [actionError, setActionError] = useState("");

    useEffect(() => {
        setNotes(item.notes ?? "");
    }, [item.notes]);

    // Update item quantity
    async function handleQuantityChange(quantity: number) {
        if (quantity < 1 || updating) return;

        setActionError("");

        try {
            await updateItem(item.id, { quantity });
        } catch (err) {
            setActionError(
                err instanceof Error
                    ? err.message
                    : "Failed to update quantity."
            );
        }
    }

    // Save item notes
    async function handleSaveNotes() {
        if (updating) return;

        setActionError("");

        try {
            await updateItem(item.id, {
                notes: notes.trim() || null,
            });
        } catch (err) {
            setActionError(
                err instanceof Error
                    ? err.message
                    : "Failed to save notes."
            );
        }
    }

    // Remove item from cart
    async function handleRemoveItem() {
        if (updating) return;

        setActionError("");

        try {
            await removeItem(item.id);
        } catch (err) {
            setActionError(
                err instanceof Error
                    ? err.message
                    : "Failed to remove item."
            );
        }
    }

    return (
        <div className="rounded-xl border border-gray-800 bg-zinc-950 p-5">

            {/* Item photograph and information */}
            <div className="flex flex-col gap-5 sm:flex-row">

                <Link
                    href={`/inventory/${item.inventory_item_id}`}
                    className="w-full shrink-0 overflow-hidden rounded-lg border border-gray-800 sm:w-36"
                >
                    <InventoryPhoto
                        key={item.preview_photo_id ?? "no-photo"}
                        photoId={item.preview_photo_id}
                        itemName={item.name}
                    />
                </Link>

                <div className="min-w-0 flex-1">

                    <Link
                        href={`/inventory/${item.inventory_item_id}`}
                        className="text-lg font-semibold text-white hover:underline"
                    >
                        {item.name}
                    </Link>

                    <p className="mt-2 text-sm text-gray-400">
                        Color: {item.colors ?? "Unknown"}
                    </p>

                    <p className="mt-1 text-sm text-gray-400">
                        Size: {item.size ?? "Unknown"}
                    </p>

                    {/* Quantity controls */}
                    <div className="mt-4 flex flex-wrap items-center gap-3">

                        <button
                            type="button"
                            aria-label="Decrease quantity"
                            disabled={updating || item.quantity <= 1}
                            onClick={() =>
                                void handleQuantityChange(item.quantity - 1)
                            }
                            className="h-9 w-9 rounded-lg border border-gray-700 hover:bg-zinc-800 disabled:opacity-40"
                        >
                            −
                        </button>

                        <span className="min-w-10 text-center font-medium">
                            {item.quantity}
                        </span>

                        <button
                            type="button"
                            aria-label="Increase quantity"
                            disabled={updating}
                            onClick={() =>
                                void handleQuantityChange(item.quantity + 1)
                            }
                            className="h-9 w-9 rounded-lg border border-gray-700 hover:bg-zinc-800 disabled:opacity-40"
                        >
                            +
                        </button>

                        <button
                            type="button"
                            disabled={updating}
                            onClick={() => void handleRemoveItem()}
                            className="ml-auto text-sm text-red-400 hover:text-red-300 disabled:opacity-40"
                        >
                            Remove
                        </button>

                    </div>
                </div>
            </div>

            {/* Item notes */}
            <div className="mt-5 border-t border-gray-800 pt-5">

                <label
                    htmlFor={`notes-${item.id}`}
                    className="text-sm text-gray-400"
                >
                    Item Notes
                </label>

                <textarea
                    id={`notes-${item.id}`}
                    value={notes}
                    disabled={updating}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Special instructions for this item..."
                    rows={3}
                    className="mt-2 w-full rounded-lg border border-gray-700 bg-zinc-900 p-3 text-sm"
                />

                <div className="mt-3 flex justify-end">
                    <button
                        type="button"
                        disabled={
                            updating ||
                            notes.trim() === (item.notes ?? "")
                        }
                        onClick={() => void handleSaveNotes()}
                        className="rounded-lg border border-gray-700 px-4 py-2 text-sm hover:bg-zinc-800 disabled:opacity-40"
                    >
                        Save Notes
                    </button>
                </div>

            </div>

            {actionError && (
                <p role="alert" className="mt-3 text-sm text-red-400">
                    {actionError}
                </p>
            )}

        </div>
    );
}

export default function CartPage() {
    const { user, loading: authLoading } = useAuth();
    const router = useRouter();

    const {
        items,
        totalItems,
        totalQuantity,
        loading,
        updating,
        error,
        refreshCart,
    } = useCart();

    // Verify authentication
    useEffect(() => {
        if (authLoading) return;

        if (!user) {
            router.replace("/login");
        } else if (user.must_change_password) {
            router.replace("/change-password");
        }
    }, [authLoading, user, router]);

    if (authLoading || !user || user.must_change_password) {
        return <p className="p-8">Checking access...</p>;
    }

    return (
        <div className="mx-auto w-full max-w-7xl px-6 py-10">

            {/* Page heading */}
            <div className="flex flex-wrap items-start justify-between gap-4">

                <div>
                    <h1 className="text-3xl font-semibold">
                        Shopping Cart
                    </h1>

                    <p className="mt-2 text-gray-400">
                        Review your selected inventory before assigning it
                        to an event.
                    </p>
                </div>

                <Link
                    href="/inventory"
                    className="rounded-lg border border-gray-700 px-4 py-2 text-sm text-gray-300 hover:bg-zinc-800"
                >
                    Continue Browsing
                </Link>

            </div>

            {/* Cart error */}
            {error && (
                <div
                    role="alert"
                    className="mt-6 rounded-lg border border-red-900 bg-red-950/30 p-4"
                >
                    <p className="text-sm text-red-400">{error}</p>

                    <button
                        type="button"
                        disabled={updating || loading}
                        onClick={() => void refreshCart()}
                        className="mt-2 text-sm text-gray-300 underline"
                    >
                        Refresh Cart
                    </button>
                </div>
            )}

            {/* Loading state */}
            {loading && items.length === 0 && (
                <p className="mt-8 text-gray-400">
                    Loading your cart...
                </p>
            )}

            {/* Empty cart */}
            {!loading && !error && items.length === 0 && (
                <div className="mt-8 rounded-xl border border-gray-800 bg-zinc-950 px-6 py-16 text-center">

                    <h2 className="text-xl font-semibold">
                        Your cart is empty
                    </h2>

                    <p className="mt-2 text-gray-400">
                        Browse the inventory and add items for your next event.
                    </p>

                    <Link
                        href="/inventory"
                        className="mt-6 inline-block rounded-lg bg-white px-5 py-3 font-medium text-black hover:bg-gray-200"
                    >
                        Browse Inventory
                    </Link>

                </div>
            )}

            {/* Cart items and summary */}
            {items.length > 0 && (
                <div className="mt-8 grid grid-cols-1 items-start gap-8 xl:grid-cols-[minmax(0,1fr)_320px]">

                    {/* Cart item list */}
                    <div className="space-y-4">

                        <h2 className="text-xl font-semibold">
                            Selected Items
                        </h2>

                        {items.map((item) => (
                            <CartItemCard
                                key={item.id}
                                item={item}
                            />
                        ))}

                    </div>

                    {/* Cart summary */}
                    <div className="rounded-xl border border-gray-800 bg-zinc-950 p-6 xl:sticky xl:top-10">

                        <h2 className="text-xl font-semibold">
                            Cart Summary
                        </h2>

                        <div className="mt-6 space-y-4">

                            <div className="flex justify-between">
                                <span className="text-gray-400">
                                    Unique Items
                                </span>

                                <span className="font-medium">
                                    {totalItems}
                                </span>
                            </div>

                            <div className="flex justify-between">
                                <span className="text-gray-400">
                                    Total Quantity
                                </span>

                                <span className="font-medium">
                                    {totalQuantity}
                                </span>
                            </div>

                        </div>

                        <div className="mt-6 space-y-3 border-t border-gray-800 pt-6">

                            <button
                                type="button"
                                disabled={
                                    loading ||
                                    updating ||
                                    !!error ||
                                    totalItems === 0
                                }
                                onClick={() => router.push("/cart/assign")}
                                className="w-full rounded-lg bg-white px-4 py-3 font-medium text-black hover:bg-gray-200 disabled:cursor-not-allowed disabled:opacity-50"
                            >
                                Continue to Event
                            </button>

                            <p className="text-center text-xs text-gray-500">
                                Select or create an event to assign your inventory.
                            </p>

                            <Link
                                href="/inventory"
                                className="block rounded-lg border border-gray-700 px-4 py-3 text-center text-sm text-gray-300 hover:bg-zinc-800"
                            >
                                Continue Browsing Inventory
                            </Link>

                        </div>

                    </div>

                </div>
            )}

        </div>
    );
}