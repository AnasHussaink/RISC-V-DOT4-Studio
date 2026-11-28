"""RISC-V DOT4 Studio — desktop test bench for a single-cycle RISC-V core with a 4-lane INT8
accelerator on FPGA (Digilent Arty A7-35T).

Modules
    protocol     UART frame constants and the host-side reference model
    serial_link  serial worker running in its own QThread
    theme        colours, fonts, stylesheet
    widgets      layout helpers
    instruments  painted widgets (lane chart, registers, instruction, frames, latency)
    board        stylised board view with the event-driven packet animation
    camera       live webcam view of the physical board
    main_window  the application window
"""
__version__ = '6.0'
