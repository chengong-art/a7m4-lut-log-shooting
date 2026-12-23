ENTRY(k60_mlut_uipc_ctl_ei_wrap_v2)

SECTIONS {
  . = 0x015679C0;
  .text : {
    KEEP(*(.text.entry_uipc))
    . = ALIGN(4);
    KEEP(*(.text.entry_gain))
    . = ALIGN(4);
    KEEP(*(.text.entry_bypass))
    . = ALIGN(4);
    KEEP(*(.text.entry_set))
    . = ALIGN(4);
    *(.text*)
    *(.rodata*)
  }
  /DISCARD/ : {
    *(.ARM.exidx*)
    *(.ARM.extab*)
    *(.ARM.attributes*)
    *(.comment*)
    *(.note*)
  }
}
