# Run from any directory: vivado -mode batch -source /path/to/create_project.tcl
set root [file normalize [file join [file dirname [info script]] ../..]]
set project_dir [file join $root ../build/vivado]
create_project dot4_studio $project_dir -part xc7a35ticsg324-1L
set_property target_language Verilog [current_project]
add_files [glob [file join $root rtl *.sv]]
add_files [file join $root programs program.mem]
set_property file_type {Memory Initialization Files} [get_files program.mem]
add_files -fileset constrs_1 [file join $root constraints arty_cpu.xdc]
import_ip -files [list [file join $root ip clk_wiz_1 clk_wiz_1.xci]]
generate_target all [get_ips clk_wiz_1]
add_files -fileset sim_1 [file join $root sim tb_uart_interactive.sv]
set_property top arty_cpu_wrapper [get_filesets sources_1]
set_property top tb_uart_interactive [get_filesets sim_1]
set_property xsim.simulate.runtime {5ms} [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
puts "Project created at $project_dir. Open dot4_studio.xpr to simulate/build."
