"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowRight, ArrowUpRight, Banknote, Check, ChevronDown, Clock3, CreditCard, Leaf, Loader2, MapPin, Minus, Plus, QrCode, Search, ShieldCheck, ShoppingBag, Smartphone, Sparkles, Star, X, Mic, Volume2, Users } from "lucide-react";
import { api, apiBase } from "@/lib/api";

type Restaurant = { id: string; name: string; city: string; cuisine: string; description: string; rating: number; price_band: number; is_open: boolean; available_safe_dishes?: number };
type Dish = { id: string; name: string; veg_type: string; jain_friendly: boolean; allergens: string[]; price: number; prep_minutes: number; rating: number; is_available: boolean; safe_for_profile: boolean };
type CartItem = { dish_id: string; name: string; restaurant_id: string; restaurant: string; unit_price: number; quantity: number; line_total: number };
type Cart = { cart_id: number | null; items: CartItem[]; subtotal: number; budget: number | null };
type Profile = { id: number; email: string; full_name: string; city: string; diet: string; allergens: string[]; default_budget: number | null };
type DeliveryAddress = { id: number; label: string; line1: string; city: string; is_default: boolean };
type OrderPreview = { confirmation_id: string; requires_additional_approval: boolean; restaurant: string; items: CartItem[]; subtotal: number; taxes: number; delivery_fee: number; total: number; eta_minutes: number; address: string | null; delivery_city: string | null };
type OrderSummary = { order_id: string; restaurant_id: string; status: string; total: number; eta_minutes: number; payment_method: string; payment_status: string; created_at: string | null; customer_name?: string | null; customer_email?: string | null; delivery_address?: string | null; delivery_city?: string | null; items: { name: string; quantity: number; unit_price: number }[] };
type PaymentAttempt = { payment_attempt_id: string; method: string; status: string; key_id?: string; razorpay_order_id?: string; qr_url?: string; expires_at?: string; amount?: number };
type RazorpayResult = { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string };
type RazorpayCheckoutOptions = { key: string; amount: number; currency: string; name: string; description: string; order_id: string; prefill: { name: string; email: string }; theme: { color: string }; config: { display: { blocks: Record<string, { name: string; instruments: { method: string }[] }>; sequence: string[]; preferences: { show_default_blocks: boolean } } }; handler: (result: RazorpayResult) => void; modal: { ondismiss: () => void } };
type RazorpayCheckout = { open: () => void };
type RazorpayWindow = Window & { Razorpay?: new (options: RazorpayCheckoutOptions) => RazorpayCheckout };

const cities = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const cuisines = ["All kitchens", "South Indian", "North Indian", "Biryani", "Chinese", "Healthy", "Street Food", "Desserts", "Seafood"];
const foodArt = ["🍲", "🥗", "🍜", "🍛", "🫓", "🥙", "🍲", "🍱"];

function money(value: number) { return `₹${value.toLocaleString("en-IN")}`; }

export default function Home() {
  const [token, setToken] = useState<string | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [cart, setCart] = useState<Cart>({ cart_id: null, items: [], subtotal: 0, budget: null });
  const [selectedRestaurant, setSelectedRestaurant] = useState<Restaurant | null>(null);
  const [menu, setMenu] = useState<Dish[]>([]);
  const [search, setSearch] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [cuisine, setCuisine] = useState("All kitchens");
  const [dietFilter, setDietFilter] = useState("My safe picks");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState<"signup" | "login">("signup");
  const [cartOpen, setCartOpen] = useState(false);
  const [ordersOpen, setOrdersOpen] = useState(false);
  const [orders, setOrders] = useState<OrderSummary[]>([]);
  const [selectedTracking, setSelectedTracking] = useState<{ order_id: string; status: string; eta_minutes: number; total: number; payment_method: string; payment_status: string; created_at: string | null; customer_name?: string | null; customer_email?: string | null; delivery_address?: string | null; delivery_city?: string | null; items: { name: string; quantity: number; unit_price: number }[]; events: { status: string; created_at: string | null }[] } | null>(null);
  const [genieOpen, setGenieOpen] = useState(false);
  const [chatText, setChatText] = useState("");
  const [chat, setChat] = useState<{ role: "assistant" | "user"; content: string; trace?: string }[]>([{ role: "assistant", content: "Hi, I'm Genie ✨ Tell me what you're craving. I'll keep your food preferences and allergies in mind." }]);
  const [preview, setPreview] = useState<OrderPreview | null>(null);
  const [addresses, setAddresses] = useState<DeliveryAddress[]>([]);
  const [selectedAddressId, setSelectedAddressId] = useState<number | null>(null);
  const [addressEntryOpen, setAddressEntryOpen] = useState(false);
  const [addressLabel, setAddressLabel] = useState("Home");
  const [paymentMethod, setPaymentMethod] = useState<"CARD" | "DEBIT" | "UPI" | "COD">("COD");
  const [upiMode, setUpiMode] = useState<"qr" | "collect">("qr");
  const [paymentAttempt, setPaymentAttempt] = useState<PaymentAttempt | null>(null);
  const [deliveryLine, setDeliveryLine] = useState("");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [maxPrice, setMaxPrice] = useState(600);
  const [minRating, setMinRating] = useState(0);
  const [listening, setListening] = useState(false);
  const [suggestions, setSuggestions] = useState<{ meal_period: string; weather: string; headline: string; picks: { restaurant_id: string; restaurant: string; dish_id: string; dish: string; price: number; cuisine: string }[] }>({ meal_period: "", weather: "", headline: "", picks: [] });
  const [groupLink, setGroupLink] = useState("");
  const [orderNotice, setOrderNotice] = useState("");
  const [confirmedOrderId, setConfirmedOrderId] = useState<string | null>(null);

  useEffect(() => {
    const stored = window.localStorage.getItem("twiggy-token");
    if (stored) setToken(stored);
  }, []);

  useEffect(() => {
    if (!token) { setRestaurants([]); return; }
    void Promise.all([loadProfile(token), loadRestaurants(token, city, cuisine, search), loadCart(token)]).catch((e: Error) => setError(e.message));
  }, [token]);

  useEffect(() => {
    if (token) void loadRestaurants(token, city, cuisine, search);
  }, [city, cuisine, search, dietFilter, maxPrice, minRating]);

  useEffect(() => {
    if (!ordersOpen || !token) return;
    let active = true;
    const poll = async () => {
      try {
        const latest = await api<OrderSummary[]>("/api/orders", token);
        if (active) setOrders(latest);
      } catch {
        // Preserve the last visible state if a polling request fails.
      }
    };
    void poll();
    const interval = window.setInterval(() => void poll(), 3000);
    return () => { active = false; window.clearInterval(interval); };
  }, [ordersOpen, token]);

  useEffect(() => {
    if (!paymentAttempt || paymentMethod !== "UPI" || upiMode !== "qr" || paymentAttempt.status !== "PENDING" || !token) return;
    let active = true;
    const pollPayment = async () => {
      try {
        const status = await api<PaymentAttempt & { order_id?: string; eta_minutes?: number; total?: number; payment_method?: string; payment_status?: string }>(`/api/payments/${paymentAttempt.payment_attempt_id}`, token);
        if (!active) return;
        setPaymentAttempt(current => current?.payment_attempt_id === status.payment_attempt_id ? { ...current, status: status.status } : current);
        if (status.status === "PAID" && status.order_id) await finishOrder({ order_id: status.order_id, eta_minutes: status.eta_minutes || preview?.eta_minutes || 0, status: "PLACED", total: status.total || preview?.total || 0, payment_method: status.payment_method || "UPI", payment_status: status.payment_status || "PAID" });
        else if (status.status === "FAILED") setError("The UPI payment was declined. You can try another method.");
        else if (status.status === "EXPIRED") setError("This UPI QR expired without a confirmed payment. Create a fresh QR to try again.");
        else if (status.status === "REFUND_PENDING") setError("Payment was captured but the order could not be placed. A refund is being processed.");
      } catch (e) { if (active) setError((e as Error).message); }
    };
    const interval = window.setInterval(() => void pollPayment(), 4000);
    void pollPayment();
    return () => { active = false; window.clearInterval(interval); };
  }, [paymentAttempt?.payment_attempt_id, paymentAttempt?.status, paymentMethod, upiMode, token]);

  useEffect(() => {
    if (!selectedTracking || !ordersOpen || !token || ["DELIVERED", "CANCELLED"].includes(selectedTracking.status)) return;
    let active = true;
    const refresh = async () => {
      try {
        const latest = await api<typeof selectedTracking>(`/api/orders/${selectedTracking.order_id}`, token);
        if (active) setSelectedTracking(latest);
      } catch { /* Keep the last known order state while offline. */ }
    };
    const interval = window.setInterval(() => void refresh(), 3000);
    return () => { active = false; window.clearInterval(interval); };
  }, [selectedTracking?.order_id, selectedTracking?.status, ordersOpen, token]);

  async function loadProfile(auth: string) {
    const data = await api<Profile>("/api/users/me", auth);
    setProfile(data); setCity(data.city);
  }
  async function loadRestaurants(auth: string, cityValue: string, cuisineValue: string, q: string) {
    const params = new URLSearchParams({ city: cityValue, max_price: String(maxPrice), min_rating: String(minRating) });
    if (cuisineValue !== "All kitchens") params.set("cuisine", cuisineValue);
    if (q) params.set("q", q);
    if (dietFilter !== "My safe picks") params.set("diet", dietFilter.toLowerCase());
    try { setRestaurants(await api<Restaurant[]>(`/api/restaurants?${params}`, auth)); } catch (e) { setError((e as Error).message); }
  }
  async function loadCart(auth = token) { if (auth) setCart(await api<Cart>("/api/cart", auth)); }
  async function openOrders() {
    if (!token) { setAuthOpen(true); return; }
    setOrdersOpen(true);
    try { setOrders(await api<OrderSummary[]>("/api/orders", token)); } catch (e) { setError((e as Error).message); }
  }

  async function openMenu(restaurant: Restaurant) {
    if (!token) { setAuthOpen(true); return; }
    setSelectedRestaurant(restaurant); setMenu([]); setError("");
    try { const data = await api<{ dishes: Dish[] }>(`/api/restaurants/${restaurant.id}/menu`, token); setMenu(data.dishes); }
    catch (e) { setError((e as Error).message); }
  }

  async function addDish(dish: Dish, quantity = 1) {
    if (!token) { setAuthOpen(true); return; }
    setBusy(true); setError("");
    try { setCart(await api<Cart>("/api/cart/items", token, { method: "POST", body: JSON.stringify({ dish_id: dish.id, quantity }) })); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function changeQuantity(item: CartItem, quantity: number) {
    if (!token) return;
    if (quantity <= 0) setCart(await api<Cart>(`/api/cart/items/${item.dish_id}`, token, { method: "DELETE" }));
    else setCart(await api<Cart>(`/api/cart/items/${item.dish_id}`, token, { method: "PATCH", body: JSON.stringify({ quantity }) }));
  }

  async function submitAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    const form = new FormData(event.currentTarget);
    const payload = { email: String(form.get("email")), password: String(form.get("password")), full_name: String(form.get("name") || "Twiggy member"), city: String(form.get("city") || city), diet: String(form.get("diet") || "veg"), allergens: String(form.get("allergens") || "").split(",").map(x => x.trim().toLowerCase()).filter(Boolean), default_budget: form.get("budget") ? Number(form.get("budget")) : null };
    try {
      const result = await api<{ token: string; user: Profile }>(authMode === "signup" ? "/api/auth/signup" : "/api/auth/login", null, { method: "POST", body: JSON.stringify(authMode === "signup" ? payload : { email: payload.email, password: payload.password }) });
      window.localStorage.setItem("twiggy-token", result.token);
      setToken(result.token);
      setProfile(result.user);
      setAuthOpen(false);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function checkout() {
    if (!token) { setAuthOpen(true); return; }
    setBusy(true); setError("");
    try {
      const saved = await api<DeliveryAddress[]>("/api/users/me/addresses", token);
      setAddresses(saved);
      const address = saved.find(item => item.is_default) || saved[0];
      if (!address) { setAddressEntryOpen(true); return; }
      await loadOrderPreview(address.id);
    }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function loadOrderPreview(addressId: number) {
    if (!token) return;
    setBusy(true); setError("");
    try {
      const orderPreview = await api<OrderPreview>("/api/orders/preview", token, { method: "POST", body: JSON.stringify({ address_id: addressId }) });
      setSelectedAddressId(addressId);
      setPreview(orderPreview);
      setPaymentAttempt(null);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function saveCheckoutAddress(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!token) return;
    const form = new FormData(event.currentTarget);
    setBusy(true); setError("");
    try {
      const created = await api<DeliveryAddress>("/api/users/me/addresses", token, { method: "POST", body: JSON.stringify({ label: addressLabel, line1: deliveryLine.trim(), city: String(form.get("city") || city), is_default: true }) });
      const updated = [...addresses.filter(item => item.is_default !== true).map(item => ({ ...item, is_default: false })), created];
      setAddresses(updated);
      setAddressEntryOpen(false);
      await loadOrderPreview(created.id);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function finishOrder(order: { order_id: string; eta_minutes: number; status: string; total: number; payment_method: string; payment_status: string }) {
    if (!token) return;
    setConfirmedOrderId(order.order_id);
    setOrderNotice(`Order confirmed · arriving in about ${order.eta_minutes} min`);
    setPreview(null); setAddressEntryOpen(false); setCartOpen(false); setPaymentAttempt(null);
    setCart({ cart_id: null, items: [], subtotal: 0, budget: cart.budget });
    setOrders(await api<OrderSummary[]>("/api/orders", token));
    setSelectedTracking(await api(`/api/orders/${order.order_id}`, token));
    setOrdersOpen(true);
  }

  async function verifyHostedPayment(attempt: PaymentAttempt, result: RazorpayResult) {
    if (!token) return;
    setBusy(true); setError("");
    try {
      const verified = await api<{ status: string; order_id?: string; eta_minutes?: number; total?: number; payment_method?: string; payment_status?: string }>(`/api/payments/${attempt.payment_attempt_id}/verify`, token, { method: "POST", body: JSON.stringify(result) });
      if (verified.status === "PAID" && verified.order_id) await finishOrder({ order_id: verified.order_id, eta_minutes: verified.eta_minutes || preview?.eta_minutes || 0, status: verified.status, total: verified.total || preview?.total || 0, payment_method: verified.payment_method || attempt.method, payment_status: verified.payment_status || "PAID" });
      else if (verified.status === "FAILED") setError("The payment was declined. Try another payment method.");
      else setError("Payment is still processing. We will update this order as soon as the provider confirms it.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function openHostedCheckout(attempt: PaymentAttempt) {
    if (!preview || !profile) return;
    const razorpayWindow = window as RazorpayWindow;
    if (!razorpayWindow.Razorpay) {
      const script = document.createElement("script");
      script.src = "https://checkout.razorpay.com/v1/checkout.js";
      script.async = true;
      document.body.appendChild(script);
      await new Promise<void>((resolve, reject) => { script.onload = () => resolve(); script.onerror = () => reject(new Error("Could not load secure payment checkout")); });
    }
    const Checkout = (window as RazorpayWindow).Razorpay;
    if (!Checkout || !attempt.key_id || !attempt.razorpay_order_id) throw new Error("Secure payment checkout is not configured");
    const options: RazorpayCheckoutOptions = {
      key: attempt.key_id,
      amount: preview.total * 100,
      currency: "INR",
      name: "Twiggy + Genie",
      description: paymentMethod === "CARD" || paymentMethod === "DEBIT" ? "Secure card payment" : "Secure UPI payment",
      order_id: attempt.razorpay_order_id,
      prefill: { name: profile.full_name, email: profile.email },
      theme: { color: "#2e6d3e" },
      config: { display: { blocks: { chosen: { name: paymentMethod === "UPI" ? "Pay using UPI" : "Pay using card", instruments: [{ method: paymentMethod === "UPI" ? "upi" : "card" }] } }, sequence: ["block.chosen"], preferences: { show_default_blocks: false } } },
      handler: result => void verifyHostedPayment(attempt, result),
      modal: { ondismiss: () => setError("Payment checkout was closed. No payment has been confirmed.") },
    };
    new Checkout(options).open();
  }

  async function startPayment() {
    if (!token || !preview || selectedAddressId === null) return;
    setBusy(true); setError("");
    try {
      const attempt = await api<PaymentAttempt>("/api/payments/initiate", token, { method: "POST", body: JSON.stringify({ confirmation_id: preview.confirmation_id, method: paymentMethod, upi_mode: upiMode, address_id: selectedAddressId, additional_approval: preview.requires_additional_approval }) });
      setPaymentAttempt(attempt);
      if (paymentMethod === "COD") {
        const order = await api<{ order_id: string; status: string; eta_minutes: number; total: number; payment_method: string; payment_status: string }>("/api/orders", token, { method: "POST", body: JSON.stringify({ confirmation_id: preview.confirmation_id, payment_attempt_id: attempt.payment_attempt_id, address_id: selectedAddressId, additional_approval: preview.requires_additional_approval }) });
        await finishOrder(order);
      } else if (paymentMethod === "UPI" && upiMode === "qr") return;
      else await openHostedCheckout(attempt);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  function startVoiceInput() {
    const browserWindow = window as unknown as { SpeechRecognition?: new () => unknown; webkitSpeechRecognition?: new () => unknown };
    const Recognition = browserWindow.SpeechRecognition || browserWindow.webkitSpeechRecognition;
    if (!Recognition) { setError("Voice recognition is not supported by this browser."); return; }
    const recognition = new Recognition() as { lang: string; interimResults: boolean; start: () => void; onresult: (event: { results: { [index: number]: { [index: number]: { transcript: string } } } }) => void; onend: () => void; onerror: () => void };
    recognition.lang = "hi-IN";
    recognition.interimResults = false;
    recognition.onresult = event => { const transcript = event.results[0]?.[0]?.transcript; if (transcript) setChatText(transcript); };
    recognition.onend = () => setListening(false);
    recognition.onerror = () => setListening(false);
    setListening(true);
    recognition.start();
  }

  function speakText(text: string) {
    if (!("speechSynthesis" in window)) { setError("Text-to-speech is not supported by this browser."); return; }
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = /[\u0900-\u097F]/.test(text) ? "hi-IN" : "en-IN";
    window.speechSynthesis.speak(utterance);
  }

  async function loadSuggestions(weather = "balanced") {
    if (!token) { setAuthOpen(true); return; }
    try { setSuggestions(await api<typeof suggestions>(`/api/suggestions?weather=${encodeURIComponent(weather)}`, token)); } catch (e) { setError((e as Error).message); }
  }

  async function createGroup() {
    if (!token) { setAuthOpen(true); return; }
    try {
      const group = await api<{ group_id: string; share_url: string; name: string }>("/api/groups", token, { method: "POST", body: JSON.stringify({ name: "Twiggy group feast" }) });
      const link = `${window.location.origin}${group.share_url}?group=${group.group_id}`;
      setGroupLink(link); await navigator.clipboard?.writeText(link);
      setOrderNotice("Group link copied — share it with your friends.");
    } catch (e) { setError((e as Error).message); }
  }
  async function sendGenie(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!chatText.trim() || !token) { setAuthOpen(!token); return; }
    const text = chatText.trim();
    const history = chat.slice(-8).map(item => ({ role: item.role, content: item.content }));
    setChat(current => [...current, { role: "user", content: text }, { role: "assistant", content: "", trace: "" }]);
    setChatText(""); setBusy(true); setError("");
    try {
      const response = await fetch(`${apiBase}/api/genie/chat/stream`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify({ text, history }) });
      if (!response.ok || !response.body) throw new Error((await response.json().catch(() => ({ detail: "Genie is unavailable" }))).detail || "Genie is unavailable");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      const toolNames: string[] = [];
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";
        for (const frame of frames) {
          const eventName = frame.match(/^event: (.+)$/m)?.[1];
          const dataLine = frame.match(/^data: (.+)$/m)?.[1];
          if (!eventName || !dataLine) continue;
          const payload = JSON.parse(dataLine);
          if (eventName === "tool") {
            toolNames.push(payload.name);
            setChat(current => { const copy = [...current]; copy[copy.length - 1] = { ...copy[copy.length - 1], trace: toolNames.join(" → ") }; return copy; });
          } else if (eventName === "text") {
            setChat(current => { const copy = [...current]; copy[copy.length - 1] = { role: "assistant", content: `${copy[copy.length - 1].content}${payload.text} `, trace: toolNames.join(" → ") }; return copy; });
          }
        }
      }
      await loadCart(token);
    } catch (e) {
      const message = (e as Error).message;
      setChat(current => { const copy = [...current]; copy[copy.length - 1] = { role: "assistant", content: message.includes("GEMINI_API_KEY") ? "Genie is temporarily unavailable. You can still browse and order directly while we reconnect." : message }; return copy; });
    } finally { setBusy(false); }
  }

  async function openTracking(orderId: string) {
    if (!token) return;
    try {
      setSelectedTracking(await api<typeof selectedTracking>(`/api/orders/${orderId}`, token));
    } catch (e) { setError((e as Error).message); }
  }

  async function cancelOrder(orderId: string) {
    if (!token) return;
    setBusy(true); setError("");
    try {
      const result = await api<{ status: string; message: string }>(`/api/orders/${orderId}/cancel`, token, { method: "POST", body: "{}" });
      setOrderNotice(result.message);
      await openTracking(orderId);
      setOrders(await api<OrderSummary[]>("/api/orders", token));
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const featured = useMemo(() => restaurants.slice(0, 3), [restaurants]);
  const safeCount = profile ? restaurants.reduce((count, item) => count + (item.available_safe_dishes || 0), 0) : 0;

  return (
    <main className="min-h-screen bg-paper text-ink">
      <header className="sticky top-0 z-30 border-b border-ink/5 bg-paper/90 backdrop-blur-xl">
        <div className="mx-auto flex h-[76px] max-w-[1440px] items-center justify-between px-5 lg:px-10">
          <a href="#home" className="flex items-center gap-2.5"><span className="flex h-10 w-10 items-center justify-center rounded-[14px] bg-leaf text-xl text-lime">✳</span><span className="text-[21px] font-black tracking-[-1.2px]">twiggy<span className="ml-1 text-leaf">+</span><span className="ml-1">genie</span></span></a>
          <nav className="hidden items-center gap-8 text-sm font-semibold text-ink/65 md:flex"><a className="hover:text-leaf" href="#explore">Explore</a><button onClick={() => setGenieOpen(true)} className="hover:text-leaf">Ask Genie</button><button onClick={() => void openOrders()} className="hover:text-leaf">My orders</button><a className="hover:text-leaf" href="#why">Our promise</a></nav>
          <div className="flex items-center gap-2 sm:gap-3">
            {profile ? <><button onClick={() => setCartOpen(true)} className="relative flex h-10 items-center gap-2 rounded-full border border-ink/10 bg-white px-3 text-sm font-bold"><ShoppingBag size={17}/><span className="hidden sm:inline">Cart</span>{cart.items.length > 0 && <span className="absolute -right-1 -top-1 flex h-5 min-w-5 items-center justify-center rounded-full bg-orange px-1 text-[10px] text-white">{cart.items.reduce((sum, i) => sum + i.quantity, 0)}</span>}</button><button onClick={() => { window.localStorage.removeItem("twiggy-token"); setToken(null); setProfile(null); }} className="flex h-10 items-center gap-2 rounded-full bg-ink px-4 text-sm font-bold text-white"><span className="flex h-6 w-6 items-center justify-center rounded-full bg-lime text-xs text-ink">{profile.full_name[0]?.toUpperCase()}</span><span className="hidden sm:block">{profile.full_name.split(" ")[0]}</span></button></> : <button onClick={() => setAuthOpen(true)} className="rounded-full bg-ink px-5 py-2.5 text-sm font-bold text-white transition hover:bg-leaf">Sign in <ArrowRight className="ml-1 inline" size={15}/></button>}
          </div>
        </div>
      </header>

      <section id="home" className="hero-glow relative overflow-hidden">
        <div className="mx-auto grid max-w-[1440px] items-center gap-8 px-5 pb-12 pt-12 md:grid-cols-[1.05fr_.95fr] md:pb-20 md:pt-16 lg:px-10 lg:pt-20">
          <div className="relative z-10">
            <div className="mb-6 inline-flex items-center gap-2 rounded-full border border-leaf/15 bg-white/80 px-3.5 py-2 text-xs font-bold uppercase tracking-[1.4px] text-leaf"><Sparkles size={14}/> Food that gets you</div>
            <h1 className="max-w-[740px] text-[clamp(3.2rem,7.3vw,6.6rem)] font-black leading-[.94] tracking-[-.075em]">Good food.<br/><span className="text-leaf">Good feeling.</span></h1>
            <p className="mt-6 max-w-[470px] text-base leading-7 text-ink/65 md:text-lg">Meet your new favorite way to order. Thoughtful local kitchens, plus an AI sidekick that remembers what matters.</p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <button onClick={() => document.getElementById("explore")?.scrollIntoView({ behavior: "smooth" })} className="rounded-full bg-leaf px-6 py-3.5 text-sm font-bold text-white shadow-lg shadow-leaf/20 transition hover:-translate-y-0.5">Find your next bite <ArrowRight size={17} className="ml-2 inline"/></button>
              <button onClick={() => setGenieOpen(true)} className="rounded-full border border-ink/15 bg-white/80 px-5 py-3.5 text-sm font-bold">Chat with Genie <Sparkles className="ml-2 inline text-leaf" size={16}/></button>
            </div>
            <div className="mt-10 flex items-center gap-4 text-sm text-ink/60"><div className="flex -space-x-2"><span className="flex h-8 w-8 items-center justify-center rounded-full border-2 border-paper bg-orange text-sm">🍲</span><span className="flex h-8 w-8 items-center justify-center rounded-full border-2 border-paper bg-lime text-sm">🥗</span><span className="flex h-8 w-8 items-center justify-center rounded-full border-2 border-paper bg-white text-sm">🫓</span></div><span><b className="text-ink">{profile ? safeCount.toLocaleString() : "3,000+"}</b> menu picks, made for you</span></div>
          </div>
          <div className="relative mx-auto w-full max-w-[600px]">
            <div className="soft-grid absolute -inset-5 rotate-3 rounded-[42px] opacity-60"/>
            <div className="relative grid grid-cols-2 gap-3 rounded-[34px] bg-[#e7eddc] p-3 sm:gap-4 sm:p-4">
              <div className="relative col-span-2 flex min-h-[220px] flex-col justify-between overflow-hidden rounded-[26px] bg-[#f7c988] p-5 sm:min-h-[250px] sm:p-7"><div className="absolute -right-1 top-0 text-[130px] drop-shadow-xl sm:text-[170px]">🍛</div><div className="relative z-10 max-w-[180px]"><span className="rounded-full bg-white/70 px-3 py-1 text-[10px] font-bold uppercase tracking-widest">Kitchen pick</span><h3 className="mt-4 text-2xl font-black leading-tight">A little spice.<br/>A lot of joy.</h3></div><div className="relative z-10 flex items-end justify-between"><span className="text-sm font-bold">Comfort, delivered.</span><span className="grid h-10 w-10 place-items-center rounded-full bg-white"><ArrowUpRight size={18}/></span></div></div>
              <div className="flex min-h-[140px] flex-col justify-between rounded-[25px] bg-leaf p-4 text-white sm:min-h-[155px] sm:p-5"><span className="text-xs font-semibold text-white/70">Made for your plate</span><div><div className="text-4xl font-black tracking-tight">100<span className="text-lime">%</span></div><div className="mt-1 text-xs text-white/75">your preferences, respected</div></div></div>
              <div className="flex min-h-[140px] flex-col justify-between rounded-[25px] bg-[#fff] p-4 sm:min-h-[155px] sm:p-5"><span className="flex items-center gap-2 text-xs font-semibold text-ink/60"><ShieldCheck size={16} className="text-leaf"/> Safety, built in</span><div><div className="text-3xl font-black tracking-tight">No guesswork.</div><div className="mt-1 text-xs text-ink/60">Allergens checked before cart.</div></div></div>
            </div>
          </div>
        </div>
        <div className="mx-auto flex max-w-[1440px] items-center justify-between px-5 pb-8 text-xs font-semibold uppercase tracking-[2px] text-ink/40 lg:px-10"><span>GOOD FOOD, GOOD MOOD</span><span className="hidden items-center gap-2 sm:flex">SCROLL TO EXPLORE <ArrowDown size={14}/></span></div>
      </section>

      <section id="explore" className="mx-auto max-w-[1440px] px-5 py-14 lg:px-10 lg:py-20">
        <div className="flex flex-col justify-between gap-5 md:flex-row md:items-end"><div><p className="mb-3 text-xs font-bold uppercase tracking-[2px] text-leaf">Your neighborhood, on a plate</p><h2 className="text-4xl font-black tracking-[-2px] sm:text-5xl">Find your kind of <span className="font-serif italic font-medium">delicious.</span></h2></div><div className="flex items-center gap-2 rounded-full border border-ink/10 bg-white px-4 py-2.5 text-sm font-semibold"><MapPin size={16} className="text-leaf"/><select aria-label="Delivery city" value={city} onChange={event => setCity(event.target.value)} className="max-w-[150px] bg-transparent outline-none">{cities.map(item => <option key={item}>{item}</option>)}</select><ChevronDown size={14}/></div></div>
        <div className="mt-8 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="relative flex-1 lg:max-w-[410px]"><Search size={18} className="absolute left-4 top-1/2 -translate-y-1/2 text-ink/40"/><input value={search} onChange={event => setSearch(event.target.value)} placeholder="Search restaurants, dishes..." className="h-12 w-full rounded-full border border-ink/10 bg-white pl-11 pr-4 text-sm outline-none transition focus:border-leaf"/></div>
          <div className="flex flex-wrap gap-2">{cuisines.map(item => <button key={item} onClick={() => setCuisine(item)} className={`rounded-full px-4 py-2.5 text-xs font-bold transition ${cuisine === item ? "bg-ink text-white" : "border border-ink/10 bg-white text-ink/65 hover:border-leaf hover:text-leaf"}`}>{item}</button>)}<button onClick={() => setFiltersOpen(!filtersOpen)} className="rounded-full border border-ink/10 bg-white px-4 py-2.5 text-xs font-bold"><ChevronDown size={14} className={`mr-1 inline transition ${filtersOpen ? "rotate-180" : ""}`}/> Filters</button></div>
        </div>
        {filtersOpen && <div className="mt-4 grid gap-4 rounded-2xl border border-ink/10 bg-white p-5 sm:grid-cols-3"><label className="text-xs font-bold">Diet safety<select value={dietFilter} onChange={e => setDietFilter(e.target.value)} className="mt-2 block w-full rounded-xl border border-ink/10 p-3 text-sm"><option>My safe picks</option><option>Veg</option><option>Jain</option><option>Eggetarian</option><option>Nonveg</option></select></label><label className="text-xs font-bold">Dish price up to {money(maxPrice)}<input type="range" min="100" max="1500" step="50" value={maxPrice} onChange={e => setMaxPrice(Number(e.target.value))} className="mt-4 block w-full accent-leaf"/></label><label className="text-xs font-bold">Minimum rating<select value={minRating} onChange={e => setMinRating(Number(e.target.value))} className="mt-2 block w-full rounded-xl border border-ink/10 p-3 text-sm"><option value={0}>Any rating</option><option value={3.5}>3.5+</option><option value={4}>4.0+</option><option value={4.5}>4.5+</option></select></label></div>}

        {!profile && <div className="mt-7 flex flex-col items-start justify-between gap-4 rounded-[26px] bg-lime p-6 sm:flex-row sm:items-center"><div><div className="text-xs font-bold uppercase tracking-widest">A smarter kind of ordering</div><div className="mt-1 text-xl font-black">Sign in to see safe picks for your profile.</div></div><button onClick={() => setAuthOpen(true)} className="rounded-full bg-ink px-5 py-3 text-sm font-bold text-white">Create your profile <ArrowRight className="ml-2 inline" size={16}/></button></div>}
        {error && <div role="alert" className="mt-4 flex items-center justify-between rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700">{error}<button onClick={() => setError("")} aria-label="Dismiss"><X size={16}/></button></div>}
        {orderNotice && <div className="mt-4 flex flex-wrap items-center gap-2 rounded-xl bg-emerald-100 px-4 py-3 text-sm font-semibold text-emerald-900"><Check size={17}/><span>{orderNotice}{confirmedOrderId && <span className="mt-1 block break-all text-xs font-medium">Order ID: {confirmedOrderId}</span>}</span>{confirmedOrderId && <button onClick={() => { setOrdersOpen(true); void openTracking(confirmedOrderId); }} className="ml-auto rounded-full bg-emerald-800 px-3 py-2 text-xs font-bold text-white">Track order</button>}<button className="ml-auto" onClick={() => { setOrderNotice(""); setConfirmedOrderId(null); }} aria-label="Dismiss confirmation"><X size={16}/></button></div>}
        <div className="mt-10 flex items-end justify-between"><div><p className="mb-2 text-xs font-bold uppercase tracking-[1.8px] text-ink/45">{restaurants.length} places in {city}</p><h3 className="text-2xl font-black tracking-tight">Around the corner</h3></div>{featured.length > 0 && <div className="hidden gap-2 sm:flex"><button className="grid h-10 w-10 place-items-center rounded-full border border-ink/15 bg-white"><ArrowDown className="rotate-90" size={16}/></button><button className="grid h-10 w-10 place-items-center rounded-full border border-ink/15 bg-white"><ArrowDown className="-rotate-90" size={16}/></button></div>}</div>
        {restaurants.length === 0 ? <div className="mt-6 rounded-[28px] border border-dashed border-ink/20 bg-white/60 py-16 text-center"><div className="text-5xl">🛵</div><p className="mt-3 font-bold">{profile ? "No matching kitchens just yet" : "Sign in to discover local kitchens"}</p><p className="mt-1 text-sm text-ink/55">Try another cuisine or relax your filters.</p></div> : <div className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">{restaurants.map((restaurant, index) => <article key={restaurant.id} className="group overflow-hidden rounded-[25px] border border-ink/5 bg-white shadow-card transition hover:-translate-y-1 hover:shadow-xl"><button onClick={() => openMenu(restaurant)} className="block w-full text-left"><div className={`relative flex h-[190px] items-center justify-center overflow-hidden ${["bg-[#f6d5bd]", "bg-[#e2e8c9]", "bg-[#e8d9f5]"][index % 3]}`}><span className="absolute -left-2 -top-7 h-36 w-36 rounded-full border-[1px] border-white/60"/><span className="absolute -bottom-16 -right-4 h-48 w-48 rounded-full border-[1px] border-white/60"/><span className="relative text-[94px] drop-shadow-md transition group-hover:scale-110">{foodArt[index % foodArt.length]}</span><span className="absolute left-4 top-4 rounded-full bg-white/90 px-3 py-1.5 text-[10px] font-bold uppercase tracking-wider">{restaurant.cuisine}</span><span className={`absolute right-4 top-4 rounded-full px-3 py-1.5 text-[10px] font-bold ${restaurant.is_open ? "bg-leaf text-white" : "bg-ink/80 text-white"}`}>{restaurant.is_open ? "Open now" : "Closed"}</span><span className="absolute bottom-4 right-4 flex items-center gap-1 rounded-full bg-white px-2.5 py-1.5 text-xs font-bold"><Star size={13} className="fill-[#f2b84b] text-[#f2b84b]"/>{restaurant.rating.toFixed(1)}</span></div><div className="p-5"><div className="flex items-start justify-between gap-3"><div><h4 className="text-lg font-black">{restaurant.name}</h4><p className="mt-1 line-clamp-2 text-sm leading-5 text-ink/55">{restaurant.description}</p></div><span className="shrink-0 rounded-full bg-paper px-2.5 py-1 text-[11px] font-bold text-ink/60">{"₹".repeat(restaurant.price_band)}</span></div><div className="mt-4 flex items-center justify-between border-t border-ink/5 pt-4"><span className="flex items-center gap-1.5 text-xs font-semibold text-ink/55"><Clock3 size={14}/> 25–40 min</span><span className="text-xs font-bold text-leaf">{restaurant.available_safe_dishes ?? 0} safe dishes <ArrowRight className="ml-1 inline" size={14}/></span></div></div></button></article>)}</div>}
      </section>

      <section id="why" className="mx-auto max-w-[1440px] px-5 pb-16 lg:px-10 lg:pb-24"><div className="grid overflow-hidden rounded-[34px] bg-ink text-white md:grid-cols-[.8fr_1.2fr]"><div className="flex flex-col justify-between bg-leaf p-7 sm:p-10"><div><span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-lime text-2xl text-ink">✳</span><p className="mt-8 text-xs font-bold uppercase tracking-[2px] text-white/70">The Twiggy promise</p><h2 className="mt-3 text-4xl font-black leading-tight tracking-[-2px]">Your plate.<br/>Your rules.</h2></div><p className="mt-10 max-w-[290px] text-sm leading-6 text-white/75">Food should feel good before it arrives. We take your preferences seriously, all the way from search to checkout.</p></div><div className="grid gap-0 sm:grid-cols-2">{[{icon:"🥬",title:"Preferences remembered",text:"Set your diet and budget once. Your feed and Genie use them every time."},{icon:"🛡️",title:"Allergens checked",text:"We filter known allergens in backend checks — not just in a chat response."},{icon:"🤝",title:"You stay in control",text:"Genie shows a cart preview and waits for your explicit yes before ordering."},{icon:"🏠",title:"Local kitchens",text:"Explore the real restaurant and dish catalogue for your selected city."}].map((item,i)=><div key={item.title} className={`border-white/10 p-6 sm:p-8 ${i%2===0?"sm:border-r":""} ${i<2?"sm:border-b":""}`}><div className="text-3xl">{item.icon}</div><h3 className="mt-5 text-base font-black">{item.title}</h3><p className="mt-2 text-sm leading-6 text-white/55">{item.text}</p></div>)}</div></div><div className="mt-8 flex flex-col items-center justify-between gap-4 text-xs text-ink/45 sm:flex-row"><span>© 2026 Twiggy + Genie</span><span>Made for good food days · India</span></div></section>

      <button onClick={() => setGenieOpen(true)} className="fixed bottom-5 right-5 z-40 flex h-14 items-center gap-2 rounded-full bg-leaf px-5 font-bold text-white shadow-xl shadow-leaf/25 transition hover:-translate-y-1"><Sparkles size={18} className="text-lime"/><span>Ask Genie</span></button>

      {selectedRestaurant && <div className="fixed inset-0 z-50 flex items-end justify-center bg-ink/45 p-0 backdrop-blur-sm sm:items-center sm:p-5" onClick={() => setSelectedRestaurant(null)}><div className="max-h-[90vh] w-full max-w-[650px] overflow-hidden rounded-t-[28px] bg-paper shadow-2xl sm:rounded-[28px]" onClick={e => e.stopPropagation()}><div className="flex items-start justify-between border-b border-ink/10 p-5 sm:p-7"><div><p className="text-xs font-bold uppercase tracking-widest text-leaf">{selectedRestaurant.cuisine} · {selectedRestaurant.city}</p><h2 className="mt-1 text-2xl font-black">{selectedRestaurant.name}</h2><p className="mt-1 text-sm text-ink/55">{selectedRestaurant.is_open ? "Open now · typical delivery 25–40 min" : "Currently closed · ordering unavailable"}</p></div><button aria-label="Close menu" onClick={() => setSelectedRestaurant(null)} className="rounded-full bg-white p-2"><X size={18}/></button></div><div className="max-h-[65vh] overflow-y-auto p-4 sm:p-6">{menu.filter(d => d.safe_for_profile).length === 0 ? <p className="py-10 text-center text-sm text-ink/55">No menu items match your current safety profile.</p> : menu.map(dish => <div key={dish.id} className={`mb-3 flex items-center justify-between gap-3 rounded-2xl border bg-white p-4 ${!dish.safe_for_profile || !dish.is_available || !selectedRestaurant.is_open ? "opacity-45" : "border-ink/5"}`}><div className="min-w-0"><div className="flex items-center gap-2"><span className={`h-2.5 w-2.5 rounded-sm border ${dish.veg_type === "nonveg" ? "border-orange bg-orange" : "border-leaf bg-leaf"}`}/><h3 className="truncate font-bold">{dish.name}</h3>{dish.jain_friendly && <Leaf size={13} className="shrink-0 text-leaf"/>}</div><p className="mt-1 text-xs text-ink/50">{dish.prep_minutes} min · {dish.allergens.length ? `Contains ${dish.allergens.join(", ")}` : "No listed allergens"}</p><div className="mt-1 text-sm font-bold">{money(dish.price)}</div></div><button disabled={!dish.safe_for_profile || !dish.is_available || !selectedRestaurant.is_open || busy} onClick={() => addDish(dish)} className="shrink-0 rounded-full bg-lime px-4 py-2 text-xs font-black text-ink disabled:cursor-not-allowed disabled:bg-ink/10">{dish.safe_for_profile ? "ADD +" : "UNSAFE"}</button></div>)}</div></div></div>}

      {cartOpen && <div className="fixed inset-0 z-50 bg-ink/35" onClick={() => setCartOpen(false)}><aside className="ml-auto flex h-full w-full max-w-[450px] flex-col bg-paper p-5 shadow-2xl sm:p-7" onClick={e => e.stopPropagation()}><div className="flex items-center justify-between"><div><p className="text-xs font-bold uppercase tracking-widest text-leaf">Your good stuff</p><h2 className="mt-1 text-2xl font-black">Your cart</h2></div><button onClick={() => setCartOpen(false)} className="rounded-full bg-white p-2"><X size={18}/></button></div><div className="mt-6 flex-1 overflow-y-auto">{cart.items.length === 0 ? <div className="grid h-full place-items-center text-center"><div><div className="text-5xl">🧺</div><p className="mt-3 font-bold">Your cart is taking a breather</p><button onClick={() => setCartOpen(false)} className="mt-4 text-sm font-bold text-leaf">Explore the menu →</button></div></div> : cart.items.map(item => <div key={item.dish_id} className="mb-3 rounded-2xl bg-white p-4"><div className="flex justify-between gap-3"><div><h3 className="font-bold">{item.name}</h3><p className="mt-1 text-xs text-ink/50">{item.restaurant} · {money(item.unit_price)} each</p></div><b>{money(item.line_total)}</b></div><div className="mt-3 flex items-center gap-3"><button onClick={() => void changeQuantity(item, item.quantity - 1)} className="grid h-7 w-7 place-items-center rounded-full bg-paper"><Minus size={13}/></button><span className="text-sm font-bold">{item.quantity}</span><button onClick={() => void changeQuantity(item, item.quantity + 1)} className="grid h-7 w-7 place-items-center rounded-full bg-paper"><Plus size={13}/></button></div></div>)}</div>{cart.budget && <div className="mb-3 text-xs text-ink/50">Budget {money(cart.budget)} · {money(Math.max(0, cart.budget-cart.subtotal))} left</div>}<div className="border-t border-ink/10 pt-4"><div className="flex justify-between text-sm"><span>Subtotal</span><b>{money(cart.subtotal)}</b></div><p className="mt-2 text-xs text-ink/50">Delivery fee confirmed in your preview.</p><button disabled={!cart.items.length || busy} onClick={() => void checkout()} className="mt-4 w-full rounded-full bg-leaf py-3.5 text-sm font-bold text-white disabled:opacity-40">Review order · {money(cart.subtotal)} <ArrowRight className="ml-2 inline" size={16}/></button></div></aside></div>}

      {ordersOpen && <div className="fixed inset-0 z-50 bg-ink/35" onClick={() => setOrdersOpen(false)}>
        <aside className="ml-auto flex h-full w-full max-w-[450px] flex-col bg-paper p-5 shadow-2xl sm:p-7" onClick={e => e.stopPropagation()}>
          <div className="flex items-center justify-between"><div><p className="text-xs font-bold uppercase tracking-widest text-leaf">Your Twiggy journey</p><h2 className="mt-1 text-2xl font-black">Order history</h2></div><button onClick={() => setOrdersOpen(false)} aria-label="Close order history" className="rounded-full bg-white p-2"><X size={18}/></button></div>
          <div className="mt-6 flex-1 overflow-y-auto">
            {orders.length ? orders.map(order => <article key={order.order_id} className="mb-3 rounded-2xl bg-white p-4"><button onClick={() => void openTracking(order.order_id)} className="w-full text-left"><div className="flex items-center justify-between"><b className="text-sm">Order #{order.order_id.slice(0, 8)}</b><span className="rounded-full bg-lime px-2.5 py-1 text-[10px] font-black">{order.status.replaceAll("_", " ")}</span></div><div className="mt-2 flex justify-between text-xs text-ink/55"><span>{money(order.total)}</span><span>{order.payment_method} · {order.payment_status}</span></div><p className="mt-1 text-[10px] text-ink/40">Kitchen {order.restaurant_id} · {order.created_at ? new Date(order.created_at).toLocaleString() : ""}</p></button><div className="mt-2 text-xs text-ink/60">{order.items.map(item => `${item.quantity} × ${item.name}`).join(" · ")}</div>{order.delivery_address && <p className="mt-1 text-[10px] text-ink/45">Deliver to {order.delivery_address}{order.delivery_city ? `, ${order.delivery_city}` : ""}</p>}</article>) : <div className="grid h-full place-items-center text-center"><div><div className="text-5xl">🛵</div><p className="mt-3 font-bold">No orders yet</p></div></div>}
            {selectedTracking && <div className="mb-4 rounded-2xl border border-ink/5 bg-white p-4"><div className="flex justify-between"><b>Order #{selectedTracking.order_id.slice(0, 8)}</b><span className={`text-xs font-bold ${selectedTracking.status === "CANCELLED" ? "text-red-600" : "text-leaf"}`}>{selectedTracking.status.replaceAll("_", " ")}</span></div><p className="mt-2 text-xs text-ink/55">{selectedTracking.status === "CANCELLED" ? "Your order has been cancelled" : `Payment: ${selectedTracking.payment_method} · ${selectedTracking.payment_status}`}</p>{selectedTracking.delivery_address && <p className="mt-1 text-xs text-ink/55">Delivery: {selectedTracking.delivery_address}{selectedTracking.delivery_city ? `, ${selectedTracking.delivery_city}` : ""}</p>}<div className="mt-4 space-y-3">{["PLACED","ACCEPTED","PREPARING","FOOD_READY","OUT_FOR_DELIVERY","DELIVERED"].map((step,index)=>{const event=selectedTracking.events.find(item=>item.status===step);const reached=Boolean(event)&&selectedTracking.status!=="CANCELLED";return <div key={step} className="flex items-center gap-3"><span className={`h-3 w-3 shrink-0 rounded-full ${reached?"bg-leaf":"bg-ink/15"}`}/><div className="text-xs"><b>{["Order Placed","Order Confirmed","Preparing Food","Food Ready","Out for Delivery","Delivered Successfully"][index]}</b><p className="text-[10px] text-ink/40">{event?.created_at ? new Date(event.created_at).toLocaleString() : "Waiting"}</p></div></div>})}{selectedTracking.status === "CANCELLED" && <div className="flex items-center gap-3 text-red-600"><span className="h-3 w-3 rounded-full bg-red-500"/><b className="text-xs">Cancelled · preserved in order history</b></div>}</div><p className="mt-3 text-xs text-ink/55">{selectedTracking.status === "DELIVERED" ? "Delivered successfully" : selectedTracking.status === "CANCELLED" ? `Payment status: ${selectedTracking.payment_status}` : `Estimated arrival: ${selectedTracking.eta_minutes} minutes`}</p>{["PLACED","ACCEPTED","PREPARING","FOOD_READY","OUT_FOR_DELIVERY"].includes(selectedTracking.status) && <button disabled={busy} onClick={() => void cancelOrder(selectedTracking.order_id)} className="mt-4 w-full rounded-full border border-red-200 bg-red-50 py-2.5 text-xs font-bold text-red-700 disabled:opacity-50">{busy ? "Cancelling…" : "Cancel order"}</button>}</div>}
          </div>
          {error && <p role="alert" className="border-t border-ink/10 pt-3 text-xs text-red-700">{error}</p>}
          <p className="border-t border-ink/10 pt-4 text-xs text-ink/50">Choose an order to see its live delivery progress.</p>
        </aside>
      </div>}
      {preview && <div className="fixed inset-0 z-[60] grid place-items-center bg-ink/50 p-4 backdrop-blur-sm"><section className="relative max-h-[calc(100vh-2rem)] w-full max-w-[620px] overflow-y-auto rounded-[28px] bg-paper p-6 shadow-2xl sm:p-8"><button onClick={() => { setPreview(null); setPaymentAttempt(null); }} aria-label="Close checkout" className="absolute right-5 top-5 rounded-full bg-white p-2"><X size={17}/></button><p className="text-xs font-bold uppercase tracking-widest text-leaf">Final review · secure checkout</p><h2 className="mt-1 text-2xl font-black">Review your order</h2><div className="mt-5 rounded-2xl bg-white p-4"><div className="flex justify-between gap-3 text-sm"><b>{preview.restaurant}</b><span className="flex shrink-0 items-center gap-1 text-ink/55"><Clock3 size={14}/>{preview.eta_minutes} min</span></div>{preview.items.map(item => <div key={item.dish_id} className="mt-3 flex justify-between gap-3 text-sm"><span className="text-ink/70">{item.quantity} × {item.name}<span className="block text-xs text-ink/45">{money(item.unit_price)} each</span></span><b>{money(item.line_total)}</b></div>)}<div className="mt-4 space-y-2 border-t border-ink/10 pt-3 text-sm"><div className="flex justify-between"><span>Subtotal</span><span>{money(preview.subtotal)}</span></div><div className="flex justify-between"><span>Taxes</span><span>{money(preview.taxes)}</span></div><div className="flex justify-between"><span>Delivery</span><span>{preview.delivery_fee === 0 ? "Free" : money(preview.delivery_fee)}</span></div><div className="flex justify-between border-t border-ink/10 pt-2 text-base font-black"><span>Total payable</span><span>{money(preview.total)}</span></div></div></div><label className="mt-4 block text-xs font-bold">Deliver to</label><select aria-label="Delivery address" value={selectedAddressId ?? ""} onChange={event => { const id = Number(event.target.value); if (id) void loadOrderPreview(id); }} className="mt-2 w-full rounded-xl border border-ink/10 bg-white p-3 text-sm"><option value="" disabled>Select delivery address</option>{addresses.map(address => <option key={address.id} value={address.id}>{address.label}: {address.line1}, {address.city}{address.is_default ? " · Default" : ""}</option>)}</select><button onClick={() => { setPreview(null); setAddressEntryOpen(true); }} className="mt-2 text-xs font-bold text-leaf">+ Add a delivery address</button>{preview.requires_additional_approval && <p className="mt-3 rounded-xl bg-orange/10 p-3 text-xs font-semibold text-orange">This order is above ₹2,000. Confirm below to approve this higher-value purchase.</p>}<h3 className="mb-2 mt-5 text-sm font-bold">Choose payment · {money(preview.total)}</h3><div className="grid gap-2 sm:grid-cols-2">{([{id:"CARD",title:"Credit card",note:"Secure provider checkout",icon:<CreditCard size={19}/>},{id:"DEBIT",title:"Debit card",note:"Bank authentication supported",icon:<CreditCard size={19}/>},{id:"UPI",title:"UPI",note:"Scan QR or use UPI securely",icon:<Smartphone size={19}/>},{id:"COD",title:"Cash on delivery",note:"Pay when your order arrives",icon:<Banknote size={19}/>} ] as const).map(method=><button key={method.id} aria-pressed={paymentMethod===method.id} onClick={()=>{setPaymentMethod(method.id);setPaymentAttempt(null);setError("");}} className={`flex items-center gap-3 rounded-2xl border p-3 text-left transition ${paymentMethod===method.id?"border-leaf bg-lime/25":"border-ink/10 bg-white hover:border-leaf"}`}><span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-lime/50 text-leaf">{method.icon}</span><span><b className="block text-sm">{method.title}</b><span className="mt-1 block text-xs text-ink/50">{method.note}</span></span></button>)}</div>{(paymentMethod === "CARD" || paymentMethod === "DEBIT") && <div className="mt-3 rounded-2xl border border-leaf/15 bg-white p-4"><div className="flex items-center gap-3"><ShieldCheck size={20} className="shrink-0 text-leaf"/><p className="text-xs leading-5 text-ink/60">Card information and bank verification are entered only in Razorpay’s secure hosted checkout. Twiggy never receives or stores card details, CVV, or OTP.</p></div></div>}{paymentMethod === "UPI" && <div className="mt-3 rounded-2xl bg-white p-4"><p className="text-sm font-bold">Choose your UPI flow</p><div className="mt-2 grid grid-cols-2 gap-2"><button onClick={()=>{setUpiMode("qr");setPaymentAttempt(null);}} className={`rounded-xl border p-3 text-xs font-bold ${upiMode==="qr"?"border-leaf bg-lime/30":"border-ink/10"}`}><QrCode className="mb-1" size={17}/>Provider QR</button><button onClick={()=>{setUpiMode("collect");setPaymentAttempt(null);}} className={`rounded-xl border p-3 text-xs font-bold ${upiMode==="collect"?"border-leaf bg-lime/30":"border-ink/10"}`}><Smartphone className="mb-1" size={17}/>UPI ID securely</button></div><p className="mt-2 text-xs leading-5 text-ink/50">UPI ID entry is handled in Razorpay Checkout. The QR is provider-issued for this exact amount.</p></div>}{paymentMethod === "COD" && <div className="mt-3 rounded-2xl bg-white p-4"><b className="text-sm">Pay on delivery</b><p className="mt-1 text-xs leading-5 text-ink/55">{money(preview.total)} will remain pending until collected by the delivery partner.</p></div>}{paymentAttempt?.qr_url && <div className="mt-3 rounded-2xl border border-leaf/15 bg-white p-4 text-center"><p className="text-sm font-bold">Scan with any UPI app</p><img src={paymentAttempt.qr_url} alt={`Razorpay UPI QR for ${money(preview.total)}`} className="mx-auto my-3 h-48 w-48 rounded-xl border border-ink/10 object-contain"/><p className="text-sm font-black">{money(preview.total)}</p>{paymentAttempt.status === "PENDING" ? <div className="mt-2 flex items-center justify-center gap-2 text-xs font-semibold text-leaf"><Loader2 className="animate-spin" size={15}/>Waiting for provider confirmation…</div> : <p className="mt-2 text-xs font-semibold text-red-700">QR {paymentAttempt.status.toLowerCase().replaceAll("_", " ")} · no order was placed</p>}</div>}{error && <p role="alert" className="mt-3 rounded-xl bg-red-50 p-3 text-xs text-red-700">{error}</p>}{(!paymentAttempt?.qr_url || ["FAILED", "EXPIRED"].includes(paymentAttempt.status)) && <button disabled={busy || selectedAddressId === null} onClick={()=>{if(paymentAttempt?.qr_url){setPaymentAttempt(null);setError("");}void startPayment();}} className="mt-5 flex w-full items-center justify-center gap-2 rounded-full bg-leaf py-3.5 text-sm font-bold text-white disabled:opacity-50">{busy?<><Loader2 className="animate-spin" size={17}/>Please wait…</>:paymentAttempt?.qr_url?`Create a fresh UPI QR · ${money(preview.total)}`:paymentMethod==="COD"?`Confirm COD order · ${money(preview.total)}`:paymentMethod==="UPI"&&upiMode==="qr"?`Create secure UPI QR · ${money(preview.total)}`:`Continue to secure payment · ${money(preview.total)}`}</button>}<p className="mt-3 text-center text-[10px] leading-4 text-ink/45">Order preview expires after 10 minutes. Taxes and delivery charges reflect current pricing rules.</p></section></div>}
      {addressEntryOpen && <div className="fixed inset-0 z-[70] grid place-items-center bg-ink/50 p-4 backdrop-blur-sm"><section className="w-full max-w-[480px] rounded-[28px] bg-paper p-6 shadow-2xl sm:p-8"><div className="flex items-start justify-between"><div><p className="text-xs font-bold uppercase tracking-widest text-leaf">Delivery details</p><h2 className="mt-1 text-2xl font-black">Add your address</h2></div><button onClick={() => setAddressEntryOpen(false)} aria-label="Close address form" className="rounded-full bg-white p-2"><X size={17}/></button></div><p className="mt-2 text-sm text-ink/55">We need a delivery address before we can calculate your arrival estimate and show payment options.</p><form onSubmit={saveCheckoutAddress} className="mt-5 grid gap-3"><input required maxLength={60} value={addressLabel} onChange={event=>setAddressLabel(event.target.value)} placeholder="Label, e.g. Home or Work" className="rounded-xl border border-ink/10 bg-white p-3.5 text-sm"/><input required maxLength={300} value={deliveryLine} onChange={event=>setDeliveryLine(event.target.value)} placeholder="House / building, street and area" className="rounded-xl border border-ink/10 bg-white p-3.5 text-sm"/><select name="city" defaultValue={profile?.city || city} className="rounded-xl border border-ink/10 bg-white p-3.5 text-sm">{cities.map(item=><option key={item}>{item}</option>)}</select>{error && <p role="alert" className="rounded-xl bg-red-50 p-3 text-xs text-red-700">{error}</p>}<button disabled={busy} className="rounded-full bg-leaf py-3.5 text-sm font-bold text-white disabled:opacity-50">{busy?"Saving address…":"Save address and review order"}</button></form></section></div>}
      {authOpen && <div className="fixed inset-0 z-[70] grid place-items-center bg-ink/50 p-4 backdrop-blur-sm"><section className="relative max-h-[calc(100vh-2rem)] w-full max-w-[480px] overflow-y-auto rounded-[28px] bg-paper p-6 shadow-2xl sm:p-8"><button onClick={() => setAuthOpen(false)} aria-label="Close sign in" className="absolute right-5 top-5 rounded-full bg-white p-2"><X size={17}/></button><span className="grid h-11 w-11 place-items-center rounded-2xl bg-lime text-xl">✳</span><p className="mt-5 text-xs font-bold uppercase tracking-widest text-leaf">{authMode === "signup" ? "Your Twiggy profile" : "Welcome back"}</p><h2 className="mt-1 text-3xl font-black">{authMode === "signup" ? "Let's make it personal." : "Good to see you again."}</h2><form onSubmit={submitAuth} className="mt-5 grid gap-3"><input required name="email" type="email" placeholder="Email address" className="rounded-xl border border-ink/10 bg-white p-3.5 text-sm outline-none focus:border-leaf"/><input required name="password" type="password" minLength={10} placeholder="Password (10+ characters)" className="rounded-xl border border-ink/10 bg-white p-3.5 text-sm outline-none focus:border-leaf"/>{authMode === "signup" && <><input required name="name" placeholder="Your name" className="rounded-xl border border-ink/10 bg-white p-3.5 text-sm outline-none focus:border-leaf"/><div className="grid grid-cols-2 gap-3"><select name="city" value={city} onChange={e => setCity(e.target.value)} className="rounded-xl border border-ink/10 bg-white p-3 text-sm">{cities.map(item => <option key={item}>{item}</option>)}</select><select name="diet" className="rounded-xl border border-ink/10 bg-white p-3 text-sm"><option value="veg">Vegetarian</option><option value="nonveg">Non-vegetarian</option><option value="jain">Jain</option><option value="eggetarian">Eggetarian</option></select></div><input name="allergens" placeholder="Allergens, comma separated (e.g. peanut, soy)" className="rounded-xl border border-ink/10 bg-white p-3.5 text-sm outline-none focus:border-leaf"/><input name="budget" type="number" min="1" placeholder="Default budget in ₹ (optional)" className="rounded-xl border border-ink/10 bg-white p-3.5 text-sm outline-none focus:border-leaf"/><p className="text-xs leading-5 text-ink/50">Your profile preferences are checked before every order.</p></>}{error && <p role="alert" className="rounded-xl bg-red-50 p-3 text-xs text-red-700">{error}</p>}<button disabled={busy} className="sticky bottom-0 z-10 mt-1 w-full rounded-full bg-leaf py-3.5 text-sm font-bold text-white shadow-lg">{busy ? "Just a moment…" : authMode === "signup" ? "Create my account" : "Sign in"}</button></form><p className="mt-4 text-center text-sm text-ink/55">{authMode === "signup" ? "Already have an account?" : "New to Twiggy?"} <button onClick={() => setAuthMode(authMode === "signup" ? "login" : "signup")} className="font-bold text-leaf">{authMode === "signup" ? "Sign in" : "Create account"}</button></p></section></div>}
      {genieOpen && <div className="fixed inset-0 z-[55] bg-ink/35 sm:bg-transparent" onClick={() => setGenieOpen(false)}><section className="fixed bottom-0 right-0 flex h-[min(700px,92vh)] w-full max-w-[430px] flex-col overflow-hidden rounded-t-[28px] bg-paper shadow-2xl sm:bottom-5 sm:right-5 sm:h-[min(690px,calc(100vh-40px))] sm:rounded-[28px]" onClick={e => e.stopPropagation()}><header className="flex items-center justify-between bg-leaf p-5 text-white"><div className="flex items-center gap-3"><span className="grid h-10 w-10 place-items-center rounded-2xl bg-lime text-ink"><Sparkles size={19}/></span><div><p className="font-black">Genie</p><p className="text-xs text-white/70">Your food sidekick · AI-powered</p></div></div><button onClick={() => setGenieOpen(false)} aria-label="Close Genie" className="rounded-full bg-white/15 p-2"><X size={17}/></button></header><div className="flex-1 space-y-3 overflow-y-auto p-4">{chat.map((item,index)=><div key={index} className={`max-w-[88%] rounded-2xl p-3.5 text-sm leading-6 ${item.role === "user" ? "ml-auto rounded-br-sm bg-lime text-ink" : "rounded-bl-sm bg-white shadow-sm"}`}>{item.content}{item.trace && <details className="mt-2 text-[10px] text-ink/45"><summary className="cursor-pointer font-bold">Tool trace</summary><p>{item.trace}</p></details>}</div>)}{busy && <div className="w-fit rounded-2xl bg-white px-4 py-3 text-sm text-ink/50">Genie is thinking…</div>}</div><div className="px-4 pb-2"><div className="flex gap-2 overflow-x-auto">{["Show cheaper options", "Something Jain", "Make it two"].map(prompt=><button key={prompt} onClick={()=>setChatText(prompt)} className="shrink-0 rounded-full border border-ink/10 bg-white px-3 py-1.5 text-[10px] font-semibold">{prompt}</button>)}</div></div><form onSubmit={sendGenie} className="flex gap-2 border-t border-ink/10 p-4"><input value={chatText} onChange={e=>setChatText(e.target.value)} placeholder={profile ? "Ask for something delicious..." : "Sign in to chat with Genie"} className="min-w-0 flex-1 rounded-full bg-white px-4 py-3 text-sm outline-none"/><button aria-label="Send message" disabled={busy} className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-leaf text-white"><ArrowRight size={18}/></button></form></section></div>}
      {profile && <div className="fixed bottom-24 left-5 z-40 flex gap-2"><button onClick={() => void loadSuggestions("rainy")} className="rounded-full border border-ink/10 bg-white px-3 py-2 text-xs font-bold shadow-lg"><Volume2 className="mr-1 inline" size={13}/>Rainy picks</button><button onClick={() => void loadSuggestions("hot")} className="rounded-full border border-ink/10 bg-white px-3 py-2 text-xs font-bold shadow-lg">Hot-day picks</button><button onClick={() => void createGroup()} className="rounded-full bg-ink px-3 py-2 text-xs font-bold text-white shadow-lg"><Users className="mr-1 inline" size={13}/>Group</button></div>}
      {profile && <button onClick={startVoiceInput} className="fixed bottom-24 right-24 z-40 grid h-12 w-12 place-items-center rounded-full border border-ink/10 bg-white text-leaf shadow-lg" aria-label="Use voice input"><Mic size={18}/>{listening && <span className="absolute h-14 w-14 animate-ping rounded-full border border-leaf/30"/>}</button>}
      {profile && (suggestions.picks.length > 0 || groupLink) && <div className="fixed bottom-40 left-5 z-40 max-w-[280px] rounded-2xl border border-ink/10 bg-white p-3 text-xs shadow-xl"><div className="flex items-center justify-between"><b>{suggestions.headline || "Group feast"}</b><button onClick={() => speakText(suggestions.headline || "Genie food suggestions are ready")} aria-label="Speak suggestions"><Volume2 size={14}/></button></div>{suggestions.picks.slice(0, 3).map(pick => <button key={pick.dish_id} onClick={() => void openMenu({ id: pick.restaurant_id, name: pick.restaurant, city, cuisine: pick.cuisine, description: "", rating: 0, price_band: 1, is_open: true } as Restaurant)} className="mt-2 block w-full rounded-xl bg-paper px-3 py-2 text-left">{pick.dish} · {money(pick.price)}</button>)}{groupLink && <div className="mt-2 break-all text-[10px] text-ink/55">{groupLink}</div>}</div>}
    </main>
  );
}
