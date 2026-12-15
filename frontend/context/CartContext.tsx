"use client";

import {
    createContext,
    useContext,
    useState,
    useEffect,
    useCallback,
    useRef,
    type ReactNode,
} from "react";

import { useAuth } from "./AuthContext";

// Individual shopping cart item
export type CartItem = {
    id: string;
    inventory_item_id: string;
    name: string;
    colors: string | null;
    size: string | null;
    quantity: number;
    notes: string | null;
    created_at: string;
    updated_at: string;
    preview_photo_id: string | null;
};

// Complete cart response from the backend
type CartResponse = {
    total_items: number;
    total_quantity: number;
    items: CartItem[];
};

// Request payload for adding an item
type AddCartItemRequest = {
    inventory_item_id: string;
    quantity: number;
    notes?: string | null;
};

// Request payload for updating an item
type UpdateCartItemRequest = {
    quantity?: number;
    notes?: string | null;
};

// Request payload for transferring the cart to an event
type FinalizeCartRequest = {
    event_id: string;
};

// Shared cart context
type CartContextType = {
    items: CartItem[];
    totalItems: number;
    totalQuantity: number;
    loading: boolean;
    updating: boolean;
    error: string;
    refreshCart: () => Promise<void>;
    addItem: (data: AddCartItemRequest) => Promise<void>;
    updateItem: (
        cartItemId: string,
        data: UpdateCartItemRequest
    ) => Promise<void>;
    removeItem: (cartItemId: string) => Promise<void>;
    finalizeCart: (eventId: string) => Promise<void>;
};

const CartContext = createContext<CartContextType | undefined>(
    undefined
);
export function CartProvider({ children }: { children: ReactNode }) {
    const { user, loading: authLoading } = useAuth();

    // Cart state
    const [items, setItems] = useState<CartItem[]>([]);
    const [totalItems, setTotalItems] = useState(0);
    const [totalQuantity, setTotalQuantity] = useState(0);

    // Request state
    const [loading, setLoading] = useState(true);
    const [updating, setUpdating] = useState(false);
    const [error, setError] = useState("");

    // Track requests to prevent outdated responses
    const requestIdRef = useRef(0);

    const sessionVersionRef = useRef(0);
    const mutationInProgressRef = useRef(false);

    // Determine whether the user can access the cart
    const userId = user?.id ?? null;

    const canAccessCart =
        !authLoading &&
        userId !== null &&
        !user?.must_change_password;

    // Reset local cart state
    const resetCart = useCallback(() => {
        requestIdRef.current += 1;

        sessionVersionRef.current += 1;
        mutationInProgressRef.current = false;

        setItems([]);
        setTotalItems(0);
        setTotalQuantity(0);
        setError("");
        setLoading(false);
        setUpdating(false);
    }, []);

    // Retrieve the authenticated user's cart
    const refreshCart = useCallback(async () => {
        if (!canAccessCart) {
            resetCart();
            return;
        }

        const requestId = ++requestIdRef.current;

        try {
            setLoading(true);
            setError("");

            const response = await fetch(
                "http://localhost:8000/cart",
                {
                    method: "GET",
                    credentials: "include",
                }
            );

            if (!response.ok) {
                throw new Error(
                    `Failed to retrieve cart: ${response.status}`
                );
            }

            const data: CartResponse = await response.json();

            if (requestId !== requestIdRef.current) {
                return;
            }

            setItems(data.items);
            setTotalItems(data.total_items);
            setTotalQuantity(data.total_quantity);

        } catch (err) {
            if (requestId !== requestIdRef.current) {
                return;
            }

            setError(
                err instanceof Error
                    ? err.message
                    : "Failed to retrieve cart."
            );

        } finally {
            if (requestId === requestIdRef.current) {
                setLoading(false);
            }
        }
    }, [canAccessCart, userId, resetCart]);

    // Synchronize the cart with authentication
    useEffect(() => {
        resetCart();

        if (authLoading) {
            setLoading(true);
        } else if (canAccessCart) {
            void refreshCart();
        }

        return () => {
            requestIdRef.current += 1;
            sessionVersionRef.current += 1;
        };
    }, [
        authLoading,
        canAccessCart,
        userId,
        refreshCart,
        resetCart,
    ]);

    // Execute a cart modification
    const modifyCart = useCallback(async (
        path: string,
        method: "POST" | "PATCH" | "DELETE",
        body?: AddCartItemRequest | UpdateCartItemRequest | FinalizeCartRequest
    ) => {
        if (!canAccessCart) {
            throw new Error("Cart access is unavailable.");
        }

        if (mutationInProgressRef.current) {
            throw new Error("Another cart operation is in progress.");
        }

        const sessionVersion = sessionVersionRef.current;

        mutationInProgressRef.current = true;
        setUpdating(true);
        setError("");

        try {
            const response = await fetch(
                `http://localhost:8000${path}`,
                {
                    method,
                    credentials: "include",
                    ...(body !== undefined
                        ? {
                            headers: {
                                "Content-Type": "application/json",
                            },
                            body: JSON.stringify(body),
                        }
                        : {}),
                }
            );

            if (!response.ok) {
                const data = await response.json().catch(() => null);

                throw new Error(
                    typeof data?.detail === "string"
                        ? data.detail
                        : `Cart operation failed: ${response.status}`
                );
            }

            // Ignore responses from a previous session
            if (sessionVersion !== sessionVersionRef.current) {
                return;
            }

            // Retrieve the updated cart from the backend
            await refreshCart();

        } catch (err) {
            if (sessionVersion === sessionVersionRef.current) {
                setError(
                    err instanceof Error
                        ? err.message
                        : "Cart operation failed."
                );
            }

            throw err;

        } finally {
            if (sessionVersion === sessionVersionRef.current) {
                mutationInProgressRef.current = false;
                setUpdating(false);
            }
        }
    }, [canAccessCart, refreshCart]);

    // Add an inventory item to the cart
    const addItem = useCallback(async (
        data: AddCartItemRequest
    ) => {
        await modifyCart("/cart", "POST", data);
    }, [modifyCart]);

    // Update an existing cart item
    const updateItem = useCallback(async (
        cartItemId: string,
        data: UpdateCartItemRequest
    ) => {
        await modifyCart(
            `/cart/${cartItemId}`,
            "PATCH",
            data
        );
    }, [modifyCart]);

    // Remove an item from the cart
    const removeItem = useCallback(async (
        cartItemId: string
    ) => {
        await modifyCart(
            `/cart/${cartItemId}`,
            "DELETE"
        );
    }, [modifyCart]);

    // Transfer the current cart to an event
    const finalizeCart = useCallback(async (
        eventId: string
    ) => {
        await modifyCart(
            "/cart/finalize",
            "POST",
            {
                event_id: eventId,
            }
        );
    }, [modifyCart]);

        return (
        <CartContext.Provider
            value={{
                items,
                totalItems,
                totalQuantity,
                loading,
                updating,
                error,
                refreshCart,
                addItem,
                updateItem,
                removeItem,
                finalizeCart,
            }}
        >
            {children}
        </CartContext.Provider>
    );
}
export function useCart() {
    const context = useContext(CartContext);

    if (context === undefined) {
        throw new Error(
            "useCart must be used within a CartProvider"
        );
    }

    return context;
}