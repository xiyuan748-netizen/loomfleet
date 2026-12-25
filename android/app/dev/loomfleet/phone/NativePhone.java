package dev.loomfleet.phone;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import java.net.InetAddress;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** One lifecycle-scoped invitation. Native networking never runs on the UI thread. */
final class NativePhone {
    private static final String FAILURE = "{\"kind\":\"error\",\"reason\":\"engine\"}";
    private static final boolean READY;
    static {
        boolean ok = false;
        try {
            System.loadLibrary("loomphone");
            ok = true;
        } catch (LinkageError | SecurityException ignored) {
            // Existing WebView direct pairing remains available.
        }
        READY = ok;
    }

    private final ConnectivityManager manager;
    private final DeviceVault vault;
    private final ConnectivityManager.NetworkCallback changes = new ConnectivityManager.NetworkCallback() {
        @Override public void onAvailable(android.net.Network network) { changed(network); }
        @Override public void onLost(android.net.Network network) { lost(network); }
        @Override public void onCapabilitiesChanged(android.net.Network network, NetworkCapabilities caps) {
            validated(network, caps.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED));
        }
    };
    private String relayHost = "";
    private long nextLookup;
    private android.os.CancellationSignal lookup;
    private android.net.Network lookupNetwork;
    private AtomicReference<List<InetAddress>> resolved;
    private boolean dialing;

    private void resetLookup() {
        if (lookup != null) lookup.cancel();
        lookup = null;
        resolved = null;
        lookupNetwork = null;
        nextLookup = 0;
        dialing = false;
    }

    private void route(JSONObject config) {
        resetLookup();
        String url = config == null ? "" : config.optString("url");
        relayHost = url.length() < 260 && url.matches("wss://loomfleet[.a-z0-9-]+/v1")
            ? url.substring(6, url.length() - 3) : "";
    }

    // Progress is emitted only after the native engine validated the invitation.
    private void retryLookup(String stage) {
        if (relayHost.isEmpty() || manager == null || android.os.Build.VERSION.SDK_INT < 29) return;
        if ("relay_wait".equals(stage) || "open".equals(stage)) { resetLookup(); return; }
        if ("relay_dial".equals(stage)) {
            boolean first = !dialing;
            dialing = true;
            if (first) return;
        } else if (!"relay_dns".equals(stage) && !"relay_route".equals(stage)) return;
        long now = android.os.SystemClock.elapsedRealtime();
        if (now < nextLookup) return;
        try {
            android.net.Network network = manager.getActiveNetwork();
            if (network == null) return;
            nextLookup = now + 8000;
            if (lookup != null) lookup.cancel();
            lookup = new android.os.CancellationSignal();
            lookupNetwork = network;
            resolved = new AtomicReference<>();
            RelayDns.refresh(network, relayHost, lookup, resolved);
        } catch (RuntimeException ignored) { /* Native retries remain active. */ }
    }

    private void attachResolution(JSONObject action) throws JSONException {
        if (resolved == null || android.os.SystemClock.elapsedRealtime() > nextLookup) return;
        List<InetAddress> found = resolved.getAndSet(null);
        if (found == null || found.isEmpty()) return;
        try {
            if (!lookupNetwork.equals(manager.getActiveNetwork())) return;
        } catch (SecurityException e) { return; }
        JSONArray answers = new JSONArray();
        for (InetAddress ip : found) {
            if (answers.length() >= 8) break;
            answers.put(ip.getHostAddress());
        }
        action.put("resolved", answers);
    }

    private boolean validated;
    private synchronized void changed(android.net.Network network) {
        if (!destroyed && !java.util.Objects.equals(lastNetwork, network)) {
            generation++;
            validated = false;
            lastNetwork = network;
            resetLookup();
        }
    }
    private synchronized void lost(android.net.Network network) {
        if (network.equals(lastNetwork)) changed(null);
    }
    private synchronized void validated(android.net.Network network, boolean ok) {
        if (network.equals(lastNetwork)) {
            if (ok && !validated) generation++;
            validated = ok;
        }
    }
    synchronized boolean remembered() { return !destroyed && READY && vault.present(); }
    synchronized boolean forget() { return !destroyed && vault.forget(); }
    private String owner = "";
    private boolean destroyed;
    private android.net.Network lastNetwork;
    private int generation;

    // Network handles and IP addresses never leave the Android process.
    synchronized int networkGeneration() {
        if (manager == null) return -1;
        try {
            android.net.Network n = manager.getActiveNetwork();
            changed(n);
            return n == null ? 0 : generation;
        } catch (SecurityException ignored) { return -1; }
    }

    NativePhone(Context context) {
        vault = new DeviceVault(context.getApplicationContext());
        manager = context.getSystemService(ConnectivityManager.class);
        if (manager != null) {
            try { manager.registerDefaultNetworkCallback(changes); }
            catch (RuntimeException ignored) { /* getActiveNetwork still works. */ }
        }
    }

    private static native byte[] dispatch(byte[] frame);

    boolean available() { return READY; }

    String network() {
        try {
            if (manager == null) return "other";
            android.net.Network network = manager.getActiveNetwork();
            if (network == null) return "none";
            NetworkCapabilities caps = manager.getNetworkCapabilities(network);
            if (caps != null) {
                if (caps.hasTransport(NetworkCapabilities.TRANSPORT_VPN)) return "vpn";
                if (caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)) return "cell";
                if (caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)) return "wifi";
                if (caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) return "ethernet";
            }
        } catch (SecurityException ignored) { }
        return "other";
    }

    synchronized String invoke(String frame) {
        if (!READY || destroyed || frame == null || frame.length() > 110592) return FAILURE;
        try {
            JSONObject call = new JSONObject(frame);
            String id = call.getString("id");
            String action = call.getString("action");
            if (!id.matches("[a-f0-9]{32}")) return FAILURE;
            if ("resume".equals(action)) {
                // Ignore all caller-provided fields other than this local operation ID.
                try {
                    JSONObject saved = vault.load();
                    route(saved);
                    frame = new JSONObject().put("action", "resume").put("id", id)
                        .put("device", saved).toString();
                } catch (Exception e) { return "{\"kind\":\"error\",\"reason\":\"unreadable\"}"; }
                owner = id;
            } else if ("begin".equals(action) || "probe".equals(action)) {
                JSONObject offer = call.optJSONObject("offer");
                route(offer == null ? null : offer.optJSONObject("relay"));
                owner = id;
            } else if (!id.equals(owner)) return FAILURE;
            // Rebuild the envelope. In particular the WebView must never
            // supply a saved device or substitute its own resolver answers.
            if (!"resume".equals(action)) {
                JSONObject safe = new JSONObject().put("action", action).put("id", id);
                switch (action) {
                    case "begin": safe.put("offer", call.getJSONObject("offer")); break;
                    case "send": safe.put("packet", call.getString("packet")); break;
                    case "poll": attachResolution(safe); break;
                    case "rebind": resetLookup(); break;
                    case "probe": case "start": case "close": break;
                    default: return FAILURE;
                }
                frame = safe.toString();
            }
            byte[] input = frame.getBytes(StandardCharsets.UTF_8);
            byte[] reply;
            try { reply = dispatch(input); } finally { Arrays.fill(input, (byte)0); }
            if ("close".equals(action)) { owner = ""; route(null); }
            if (reply == null) return FAILURE;
            String response = new String(reply, StandardCharsets.UTF_8);
            Arrays.fill(reply, (byte)0);
            if ("poll".equals(action) || response.contains("\"device\"")) {
                JSONObject event = new JSONObject(response);
                if ("progress".equals(event.optString("kind")) && "poll".equals(action))
                    retryLookup(event.optString("reason"));
                if ("store".equals(event.optString("kind")) && "poll".equals(action)) {
                    try {
                        vault.save(event.getJSONObject("device"));
                        return "{\"kind\":\"remembered\"}";
                    } catch (Exception e) { return "{\"kind\":\"not_saved\"}"; }
                }
                if (event.has("device")) return FAILURE;
            }
            return response;
        } catch (JSONException | LinkageError ignored) { return FAILURE; }
    }

    synchronized void destroy() {
        if (!owner.isEmpty()) invoke("{\"action\":\"close\",\"id\":\"" + owner + "\"}");
        resetLookup();
        destroyed = true;
        if (manager != null) {
            try { manager.unregisterNetworkCallback(changes); } catch (RuntimeException ignored) { }
        }
    }
}
