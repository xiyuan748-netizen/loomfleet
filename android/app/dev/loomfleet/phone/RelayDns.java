package dev.loomfleet.phone;

import android.net.DnsResolver;
import android.net.Network;
import android.os.CancellationSignal;
import java.net.InetAddress;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;

/** Query only the active network's resolver on Android 10+. No DNS server,
 * network configuration or relay hostname changes. The caller discards an
 * answer if the default network or the session changed during the query. */
@android.annotation.TargetApi(29)
final class RelayDns {
    private RelayDns() {}

    static void refresh(Network network, String host, CancellationSignal cancel,
                        AtomicReference<List<InetAddress>> result) {
        DnsResolver.getInstance().query(network, host, DnsResolver.FLAG_NO_CACHE_LOOKUP,
            Runnable::run, cancel, new DnsResolver.Callback<List<InetAddress>>() {
                @Override public void onAnswer(List<InetAddress> answers, int code) {
                    if (code == 0 && !cancel.isCanceled()) result.set(answers);
                }
                @Override public void onError(DnsResolver.DnsException e) { }
            });
    }
}
