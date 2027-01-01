package com.yuvabiller.yuva_owner;

/** One-shot, Activity-local recovered result. Only the external-request marker is restorable.
 * Neither URI nor invitation is placed in Bundle, Intent extras or durable storage. */
final class PairingRecovery<T> {
    private boolean expected;
    private boolean delivered;
    private boolean reading;
    private T ready;
    void restore(boolean pending) { expected = pending; delivered = false; }
    boolean expected() { return expected; }
    boolean busy() { return expected || reading || ready != null; }
    boolean needsRetryOnDeath() { return expected || reading || ready != null; }
    /** Only called from the actual Android Activity result dispatcher, not Intent launch. */
    boolean acceptDelivered() {
        if (delivered || reading || ready != null) return false;
        delivered = true;
        expected = false;
        reading = true;
        return true;
    }
    void observeNormalResult() { delivered = true; }
    boolean begin() {
        if (!expected) return false;
        return acceptDelivered();
    }
    boolean finish(T value) {
        if (!reading || value == null) return false;
        reading = false;
        ready = value;
        return true;
    }
    T take() {
        T value = ready;
        ready = null;
        return value;
    }
    boolean expireExpected() {
        if (!begin()) return false;
        return true;
    }
    void clear() { expected = false; delivered = true; reading = false; ready = null; }
}
