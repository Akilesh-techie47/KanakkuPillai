package com.kanakkupillai.mobile;
final class ForegroundGateTest {
    static int count;
    static void ok(boolean value){if(!value)throw new AssertionError();count++;}
    public static void main(String[] args){
        ForegroundGate f=new ForegroundGate();
        ok(f.capture()==-1);ok(!f.allows(-1));ok(!f.allows(0));
        f.resume();long preview=f.capture();ok(f.allows(preview));
        f.pause();ok(!f.allows(preview));ok(f.capture()==-1);
        f.resume();long after=f.capture();ok(after!=preview);ok(!f.allows(preview));ok(f.allows(after));
        // Former hasWindowFocus-only callback after rapid background/resume would open.
        boolean focus=true;ok(focus&&!f.allows(preview));
        long backup=f.capture();f.pause();f.pause();ok(!f.allows(backup));
        f.resume();ok(!f.allows(backup));ok(f.allows(f.capture()));
        long chooser=f.capture();f.resume();ok(f.allows(chooser)); // duplicate resume does not revoke
        f.pause();ok(!f.allows(chooser));f.resume();ok(!f.allows(chooser));
        System.out.println("Foreground chooser gate tests passed: "+count);
    }
}
