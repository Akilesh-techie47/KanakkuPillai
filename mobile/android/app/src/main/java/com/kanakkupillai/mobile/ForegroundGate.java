package com.kanakkupillai.mobile;

/** A private-data chooser request is valid only in its original uninterrupted foreground. */
final class ForegroundGate {
    private long epoch;
    private boolean resumed;
    synchronized void resume(){resumed=true;}
    synchronized void pause(){if(resumed){resumed=false;epoch++;}}
    synchronized long capture(){return resumed?epoch:-1;}
    synchronized boolean allows(long request){return resumed&&request>=0&&request==epoch;}
}
