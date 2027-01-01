package com.yuvabiller.yuva_owner;
/** In-memory, single-use callback; no URI, secret or invite survives Activity recreation. */
final class PairingPicker<T> {
    private T pending;
    synchronized boolean begin(T callback) {
        if (callback==null || pending!=null) return false;
        pending=callback; return true;
    }
    synchronized boolean isPending(){return pending!=null;}
    synchronized T take(){T callback=pending;pending=null;return callback;}
}
