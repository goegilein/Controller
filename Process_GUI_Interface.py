from PyQt6 import uic
from PyQt6.QtWidgets import QListWidgetItem, QFileDialog, QMessageBox
from BaseClasses import BaseClass, TextLogger, SignalEmitter
from PyQt6.QtGui import QIcon#
from PathManager import get_gui_file_path
import theme
import re

class ProcessInterface(BaseClass):
    def __init__(self, gui, process_handler):
        super().__init__()
        self.gui = gui
        self.process_handler = process_handler
        self.widget_path = str(get_gui_file_path("process_step_widget.ui"))

        # Add gui callbacks
        self.add_process_step_button = gui.add_process_step_button
        self.add_process_step_button.clicked.connect(self.add_process_step)

        self.process_steps_listWidget = gui.process_steps_listWidget
        self.process_steps_listWidget.model().rowsMoved.connect(self.on_rows_moved)

        # Process Control
        self.toggle_process_button=gui.toggle_process_button
        self.toggle_process_button.clicked.connect(self.toggle_process)

        self.cancel_process_button=gui.cancel_process_button
        self.cancel_process_button.clicked.connect(self.cancel_process)

        self.run_bounding_box_button =gui.run_bounding_box_button
        self.run_bounding_box_button.clicked.connect(self.run_bounding_box)
        self.bounding_box_step_combobox = gui.bounding_box_step_combobox
        self.bounding_box_step_combobox.currentIndexChanged.connect(lambda index: self.update_bounding_box_ui(reset_list=False))  #update tooltip when changing selected step in combobox
    

        #Log tracking
        self.log_textEdit=gui.log_textEdit
        logger = TextLogger(log_object="Process", log_widget=self.log_textEdit)
        self.process_handler.set_log_callback(logger.log)

        # update UI for Process State
        self.process_state_edit = gui.process_state_edit
        process_logger = TextLogger(log_object="Process", log_widget=self.process_state_edit, add_stamp=False)
        self.process_handler.set_process_state_callback(process_logger.log)
        self.process_handler.set_process_state_callback(self.update_process_state)

        # update UI for Remaining Time
        self.time_remaining_edit = gui.time_remaining_edit
        time_remaining_logger = TextLogger(log_object="Process", log_widget=self.time_remaining_edit, add_stamp=False)
        self.process_handler.set_remaining_time_callback(time_remaining_logger.log)

        #update available rot motors in combobox when changed
        self.process_handler.rot_motor_controller.set_connected_callback(lambda connected: self.set_available_rot_motors())


    def add_process_step(self):
        """
        Add a new process step to the job handler and link a GUI element to it
        """
        name = f"Process Step {len(self.process_handler.process_step_list)+1}"
        step = self.process_handler.add_process_step(name=name)

        # put widget it into the list
        widget = theme.load_ui(self.widget_path)
        widget.axis_position_callback = None   # position callbacks of this step, removed with it (B27)
        widget.rot_position_callback = None    # (motor, callback)
        item = QListWidgetItem()
        item.setSizeHint(widget.sizeHint())
        self.process_steps_listWidget.addItem(item)
        self.process_steps_listWidget.setItemWidget(item, widget)

        widget.step_name_edit.setText(step.name)
        widget.step_name_edit.editingFinished.connect(lambda _, s=step, w=widget: self.set_step_name(s,w))

        widget.wp_x_spinbox.setValue(step.work_position[0])
        widget.wp_y_spinbox.setValue(step.work_position[1])
        widget.wp_z_spinbox.setValue(step.work_position[2])

        widget.wp_x_spinbox.valueChanged.connect(lambda _, s=step, w=widget: self.set_step_wp(s,w))
        widget.wp_y_spinbox.valueChanged.connect(lambda _, s=step, w=widget: self.set_step_wp(s,w))
        widget.wp_z_spinbox.valueChanged.connect(lambda _, s=step, w=widget: self.set_step_wp(s,w))
        widget.wp_r_spinbox.valueChanged.connect(lambda _, s=step, w=widget: self.set_step_wp(s,w))
        
        widget.remove_button.clicked.connect(lambda _, s=step, w=widget: self.remove_process_step(s,w))
        widget.load_file_button.clicked.connect(lambda _, s=step, w=widget: self.set_step_nc_file(s,w))

        widget.set_current_pos_button.clicked.connect(lambda _, s=step, w=widget, b=True: self.set_step_wp(s,w,b))
        widget.go_to_wp_button.clicked.connect(lambda _, s=step: self.go_to_step_wp(s))

        #part rotation (v2.0, P2.6): only with the machine-core process handler
        if hasattr(self.process_handler, "set_step_from_stored_point"):
            from step_rotation_ui import add_rotation_button
            add_rotation_button(self, step, widget)

        #rotation motor
        self.set_available_rot_motors([widget])
        widget.rot_mot_combobox.currentTextChanged.connect(lambda _, s=step, w=widget: self.set_rot_motor_id(s,w))
        widget.corr_rad_err_checkbox.toggled.connect(lambda checked, s=step, w=widget: self.set_corr_rad_err(s, w, checked))
        self.update_corr_rad_err(step, widget)


        #position tracking Axis
        position_emitter = SignalEmitter()

        def update_axis_pos(position = None):
            abs_pos = self.process_handler.controller.abs_position
            if abs_pos is None:
                return
            if hasattr(self.process_handler, "part_coordinates"):  # part frame of a rotated step (P2.6)
                rel = self.process_handler.part_coordinates(step, abs_pos)
            else:
                rel = [abs_pos[i] - step.work_position[i] for i in range(3)]
            widget.rel_x_spinbox.setValue(rel[0])
            widget.rel_y_spinbox.setValue(rel[1])
            widget.rel_z_spinbox.setValue(rel[2])
        
        def threadsave_update_axies(position):
            position_emitter.list_signal.emit(position)
            
        position_emitter.list_signal.connect(update_axis_pos)
        self.process_handler.controller.add_position_changed_callback(threadsave_update_axies)  # Set the position changed callback to track position
        widget.axis_position_callback = threadsave_update_axies  # removed again with the step (B27)

        #refresh combobox for bounding box run
        self.update_bounding_box_ui()

    def remove_process_step(self, process_step, widget):
        """
        Remove a process step from the job handler and update the UI.
        :param index: Index of the process step to remove.
        """
        removed=self.process_handler.remove_process_step(process_step)

        if removed: #update the gui as well
            #stop the position updates first, they would write into the deleted widget (B27)
            self._drop_callback(self.process_handler.controller, "position_changed_callbacks", widget.axis_position_callback)
            self._drop_rot_position_callback(widget)
            for i in range(self.process_steps_listWidget.count()):
                item = self.process_steps_listWidget.item(i)
                if self.process_steps_listWidget.itemWidget(item) is widget:
                    self.process_steps_listWidget.takeItem(i)
                    # also remove from backend
                    #del self.process_step_list[i]
                    #self.process_step_list.remove(process_step)
                    widget.deleteLater()
                    break
        
        #refresh combobox for bounding box run
        self.update_bounding_box_ui()

    @staticmethod
    def _drop_callback(owner, attr, callback):
        """Remove a callback from owner.<attr>. A new list is assigned, so a worker thread iterating the old one is not disturbed."""
        if callback is not None:
            setattr(owner, attr, [cb for cb in getattr(owner, attr) if cb is not callback])

    def _drop_rot_position_callback(self, widget):
        if widget.rot_position_callback is not None:
            motor, callback = widget.rot_position_callback
            self._drop_callback(motor, "position_changed_callback", callback)
            widget.rot_position_callback = None

    def on_rows_moved(self, parent, start, end, dest, row):
        """
        Keep track in backend line of process list when UI elements are moved
        """
        # e.g. start==2, end==2, row==5 means item 2 moved to after index 4
        if row > start:
            row -= 1
        self.process_handler.move_step(start, row)
    
    def set_step_name(self, process_step, widget):
        process_step.name = widget.step_name_edit.text()
        self.update_bounding_box_ui()

    
    def set_step_wp(self, process_step, widget, set_to_current=False):
        """
        Change a Process step's workposition based on UI input.
        :param process_step: handle to the process step of type ProcessStep.
        :param widget: handle to the gui widget in the list.
        """
        if set_to_current:
            new_work_position = self.process_handler.set_step_wp_current(process_step)
            if new_work_position is None:
                return
            else:
                #block signal to avoid recursion
                widget.wp_x_spinbox.blockSignals(True)
                widget.wp_y_spinbox.blockSignals(True)
                widget.wp_z_spinbox.blockSignals(True)
                widget.wp_r_spinbox.blockSignals(True)
                widget.wp_x_spinbox.setValue(new_work_position[0])
                widget.wp_y_spinbox.setValue(new_work_position[1])
                widget.wp_z_spinbox.setValue(new_work_position[2])
                widget.wp_r_spinbox.setValue(new_work_position[3])
                widget.wp_x_spinbox.blockSignals(False)
                widget.wp_y_spinbox.blockSignals(False)
                widget.wp_z_spinbox.blockSignals(False)
                widget.wp_r_spinbox.blockSignals(False)

        else:
            new_work_position = [widget.wp_x_spinbox.value(),
                                 widget.wp_y_spinbox.value(),
                                 widget.wp_z_spinbox.value(),
                                 widget.wp_r_spinbox.value()
                                ]
            self.process_handler.set_step_wp_to(process_step, new_work_position)

    def go_to_step_wp(self, process_step):
        self.process_handler.go_to_step_wp(process_step)

    def refresh_step_widget(self, process_step, widget):
        """Show the step's work position again (e.g. after it was taken from a stored position)."""
        boxes = (widget.wp_x_spinbox, widget.wp_y_spinbox, widget.wp_z_spinbox, widget.wp_r_spinbox)
        for box, value in zip(boxes, process_step.work_position):
            box.blockSignals(True)
            box.setValue(value)
            box.blockSignals(False)
        self.update_bounding_box_ui(reset_list=False)

    def set_step_nc_file(self, process_step, widget, browse_file=True):
        """
        Set the NC file for a process step based on UI input.
        :param process_step: handle to the process step of type ProcessStep.
        :param widget: handle to the gui widget in the list.
        :param file_path: Path to the NC file (optional).
        """
        
        if browse_file:
            file_path, _ = QFileDialog.getOpenFileName(
            parent=widget,
            caption="Select a file for this step",
            directory="",
            filter="J-code Files (*.jcode);;All Files (*)"   # .jcode by default; .nc via "All Files"
        )
            if file_path is None:
                return
            self.process_handler.set_step_nc_file(process_step, file_path)
            widget.filename_edit.blockSignals(True)
            widget.filename_edit.setText(file_path)
            widget.filename_edit.blockSignals(False)
        else:
            file_path=widget.filename_edit.currentText()
            self.process_handler.set_step_nc_file(process_step, file_path)
        
        if file_path is not None:
            self.process_handler.recalc_process_params()
        self.update_corr_rad_err(process_step, widget, uncheck=True)  # a new file needs a new check (P6.1)

        self.update_bounding_box_ui(reset_list=False)  #update bounding box list without resetting the selected item
    
    def set_rot_motor_id(self, process_step, widget):
        motor_string = widget.rot_mot_combobox.currentText()
        m = re.match(r'^\s*RotMot\s+(-?\d+)\s*$', motor_string)
        if not m:
            motor_id = None
        else:
            try:
                motor_id = int(m.group(1))
            except ValueError:
                motor_id = None
        process_step.rot_motor_id = motor_id
        self._drop_rot_position_callback(widget)  #the previous motor no longer updates this step (B27)

        if motor_id is not None:
            motor = self.process_handler.rot_motor_controller.get_motor_by_id(motor_id)[0]

            widget.wp_r_spinbox.setEnabled(True)
            #set current rot motor pos as work pos
            current_pos_deg = motor.get_current_angle()
            widget.wp_r_spinbox.setValue(current_pos_deg)
            
            #position tracking RotMotor
            position_emitter = SignalEmitter()

            def update_pos_threadsave(position):
                position_emitter.float_signal.emit(position)

            def update_current_position(position):
                widget.rel_r_spinbox.setValue(position - process_step.work_position[3])

            position_emitter.float_signal.connect(update_current_position)
            motor.set_position_changed_callback(update_pos_threadsave)
            widget.rot_position_callback = (motor, update_pos_threadsave)

        else:
            widget.wp_r_spinbox.setEnabled(False)
            widget.wp_r_spinbox.setValue(0)
            process_step.work_position[3]=0  #reset rot pos in wp
        self.update_corr_rad_err(process_step, widget)

    # ------------------------------------------------------------------ CorrRadErr (P6.1)
    @staticmethod
    def corr_rad_err_possible(process_step):
        """CorrRadErr needs a rotary motor and a .jcode file (its <stem>_info.json holds the radii)."""
        return process_step.rot_motor_id is not None and str(process_step.nc_file or "").lower().endswith(".jcode")

    def update_corr_rad_err(self, process_step, widget, uncheck=False):
        """Enable the box only when possible; untick it when it is not (or `uncheck`, e.g. after a file change)."""
        box = widget.corr_rad_err_checkbox
        possible = self.corr_rad_err_possible(process_step)
        if (uncheck or not possible) and (box.isChecked() or process_step.corr_rad_err):
            box.blockSignals(True)
            box.setChecked(False)
            box.blockSignals(False)
            process_step.corr_rad_err = False
            self.process_handler.last_log = f"{process_step.name}: CorrRadErr off"
        box.setEnabled(possible)

    def set_corr_rad_err(self, process_step, widget, checked):
        if checked:
            from machine_core.radial import check_job
            problem = check_job(process_step.nc_file) if self.corr_rad_err_possible(process_step) \
                else "CorrRadErr needs a rotary motor and a .jcode file."
            if problem:
                box = widget.corr_rad_err_checkbox
                box.blockSignals(True)
                box.setChecked(False)
                box.blockSignals(False)
                process_step.corr_rad_err = False
                self.process_handler.last_log = f"Error: {process_step.name}: CorrRadErr not switched on: {problem}"
                QMessageBox.warning(widget, "CorrRadErr", f"CorrRadErr cannot be switched on:\n{problem}")
                return
        process_step.corr_rad_err = bool(checked)
        self.process_handler.last_log = f"{process_step.name}: CorrRadErr {'on' if checked else 'off'}"

    
    def set_available_rot_motors(self, widgets_list=None):
        """
        Update the available rotational motors in the combobox of each process step.
        :param motor_list: List of available rotational motor objects.
        """
        
        if widgets_list is None: #update all widgets
            widgets_list = []
            for i in range(self.process_steps_listWidget.count()):
                widgets_list.append(self.process_steps_listWidget.itemWidget(self.process_steps_listWidget.item(i)))

        motor_list = self.process_handler.rot_motor_controller.motors

        for widget in widgets_list:
            widget.rot_mot_combobox.clear()
            widget.rot_mot_combobox.addItem("None")
            for motor in motor_list:
                widget.rot_mot_combobox.addItem(f"RotMot {motor.ID}")
            widget.rot_mot_combobox.setCurrentIndex(0)  # set to None by default

    def toggle_process(self):
        state =self.process_handler.process_state
        if state=="Idle":
            self.process_handler.start_process()
            # icon = QIcon("GUI_files/resources/pause.png")
            # self.toggle_process_button.setIcon(icon)
        elif state == "Running":
            self.process_handler.pause_process()
            # icon = QIcon("GUI_files/resources/start.png")
            # self.toggle_process_button.setIcon(icon)
        elif state == "Paused":
            self.process_handler.resume_process()
            # icon = QIcon("GUI_files/resources/pause.png")
            # self.toggle_process_button.setIcon(icon)
    
    def cancel_process(self):
        self.process_handler.cancel_process()
        # icon = QIcon("GUI_files/resources/start.png")
        # self.toggle_process_button.setIcon(icon)
    

    def update_process_state(self, state):
        # pictograms via PathManager, tinted for the theme (B19: the relative path broke in the exe)
        if state == "Running":
            theme.set_icon(self.toggle_process_button, "pause.png")
            self.cancel_process_button.setEnabled(True)
        elif state == "Paused":
            theme.set_icon(self.toggle_process_button, "start.png")
            self.cancel_process_button.setEnabled(True)
        elif state == "Idle":
            theme.set_icon(self.toggle_process_button, "start.png")
            self.cancel_process_button.setEnabled(False)

    def run_bounding_box(self):
        step_to_run = self.bounding_box_step_combobox.currentIndex()
        
        in_laser_coord=False
        if self.gui.bounding_box_mode_combobox.currentText()=="Laser":
            in_laser_coord=True

        if step_to_run is None or step_to_run < 0:
            return
        elif step_to_run == 0:
            for idx,steps in enumerate(self.process_handler.process_step_list):
                self.process_handler.run_bounding_box(idx, in_laser_coord)
        else:
            self.process_handler.run_bounding_box(step_to_run-1, in_laser_coord)
    
    def update_bounding_box_ui(self, reset_list=True):
        if reset_list:
            self.bounding_box_step_combobox.clear()
            self.bounding_box_step_combobox.addItem('All')
            for idx,step in enumerate(self.process_handler.process_step_list):
                self.bounding_box_step_combobox.addItem(f'{step.name}')
        
        total_bb = [[float('inf'), float('-inf')], [float('inf'), float('-inf')], [float('inf'), float('-inf')]]
        for idx,step in enumerate(self.process_handler.process_step_list):
            total_bb[0][0] = min(total_bb[0][0], step.bounding_box[0][0])
            total_bb[0][1] = max(total_bb[0][1], step.bounding_box[0][1])
            total_bb[1][0] = min(total_bb[1][0], step.bounding_box[1][0])
            total_bb[1][1] = max(total_bb[1][1], step.bounding_box[1][1])
            total_bb[2][0] = min(total_bb[2][0], step.bounding_box[2][0])
            total_bb[2][1] = max(total_bb[2][1], step.bounding_box[2][1])
            if step.name == self.bounding_box_step_combobox.currentText():
                self.run_bounding_box_button.setToolTip(f"Run bounding box for {step.name} with Dimensions: \n X: {step.bounding_box[0][0]:.2f} to {step.bounding_box[0][1]:.2f}mm\nY: {step.bounding_box[1][0]:.2f} to {step.bounding_box[1][1]:.2f}mm\nZ: {step.bounding_box[2][0]:.2f} to {step.bounding_box[2][1]:.2f}mm")
                break

        if self.bounding_box_step_combobox.currentText() == 'All':
            self.run_bounding_box_button.setToolTip(f"Run bounding box for All Steps with Dimensions: \n X: {total_bb[0][0]:.2f} to {total_bb[0][1]:.2f}mm\nY: {total_bb[1][0]:.2f} to {total_bb[1][1]:.2f}mm\nZ: {total_bb[2][0]:.2f} to {total_bb[2][1]:.2f}mm")




        
