package com.yuvabiller.yuva_owner;
final class PairingPickerTest {
  static int n;
  static void ok(boolean v){if(!v)throw new AssertionError();n++;}
  public static void main(String[] args){
    PairingPicker<String> p=new PairingPicker<>();
    ok(!p.isPending());ok(!p.begin(null));ok(p.begin("first"));ok(p.isPending());ok(!p.begin("second"));
    ok("first".equals(p.take()));ok(!p.isPending());ok(p.take()==null);
    ok(p.begin("cancel"));ok("cancel".equals(p.take()));ok(p.take()==null);
    ok(p.begin("old Activity"));PairingPicker<String> recreated=new PairingPicker<>();ok(recreated.take()==null);
    ok("old Activity".equals(p.take()));ok(recreated.begin("explicit retry"));ok("explicit retry".equals(recreated.take()));
    System.out.println("Pairing callback checks passed: "+n);
  }
}
