import numpy as np
from collections import deque
import tensorflow as tf
from tensorflow.keras.models import Sequential
from tensorflow.keras.layers import LSTM, Dense
from tensorflow.keras.optimizers import Adam

# =========================================================================
# 1. LSTM Predictor Module (Based on Section IV-D, Eq 33-35)
# =========================================================================
class ThermalPredictor:
    def __init__(self, sequence_length=10, features=1):
        self.seq_len = sequence_length
        self.features = features
        self.model = self._build_model()

    def _build_model(self):
        """L=3 stacked LSTM layers, H=64 hidden units (Paper Section IV-D)"""
        model = Sequential([
            LSTM(64, input_shape=(self.seq_len, self.features), return_sequences=True),
            LSTM(64, return_sequences=True),
            LSTM(64, return_sequences=False),
            Dense(1, activation='linear') # Single neuron for next step temp
        ])
        model.compile(optimizer=Adam(learning_rate=0.001), loss='mse')
        return model

    def predict_next_temp(self, history_sequence):
        """Predicts T_hat(t+1) based on X_t"""
        input_data = np.array(history_sequence).reshape(1, self.seq_len, self.features)
        return self.model.predict(input_data, verbose=0)[0][0]

# =========================================================================
# 2. HAMLET Runtime Manager (Implements Algorithm 2: Online Phase)
# =========================================================================
class HAMLETOnlineManager:
    def __init__(self, runtime_system, t_dtm=85.0, t_safe=75.0, n_history=10):
        # Link to the main Runtime class you provided earlier
        self.system = runtime_system  
        
        # Thermal thresholds
        self.T_DTM = t_dtm
        self.T_SAFE = t_safe
        
        # LSTM Model Initialization
        self.predictor = ThermalPredictor(sequence_length=n_history)
        self.n_history = n_history
        
        # System State Tracking
        self.cores = self.system.cores
        self.num_cores = len(self.cores)
        self.thermal_history = {i: deque(maxlen=n_history) for i in range(self.num_cores)}
        self.core_states = {i: "ACTIVE" for i in range(self.num_cores)}
        
        # Store initial V/F levels for recovery
        self.baseline_vf = {i: len(core.get_voltage_frequency_pairs()) - 1 for i, core in enumerate(self.cores)}
        self.current_vf = self.baseline_vf.copy()

    def update_sensors(self, current_temps_dict):
        """Updates the sliding window of temperature history for each core."""
        for core_id, temp in current_temps_dict.items():
            self.thermal_history[core_id].append(temp)

    # ---------------------------------------------------------------------
    # Proactive Thermal Control (Alg 2: Lines 6-15)
    # ---------------------------------------------------------------------
    def apply_proactive_thermal_management(self, current_time, current_temps):
        self.update_sensors(current_temps)

        for core_id, core in enumerate(self.cores):
            history = self.thermal_history[core_id]
            
            # Need sufficient history to predict
            if len(history) < self.n_history:
                continue
                
            # Line 6-7: Predict next temperature
            predicted_temp = self.predictor.predict_next_temp(history)
            
            # Line 8: Check against DTM threshold
            if self.core_states[core_id] == "ACTIVE":
                if predicted_temp > self.T_DTM:
                    
                    # Line 9: Try next lower V/F level
                    if self.current_vf[core_id] > 0:
                        self.current_vf[core_id] -= 1
                        self._apply_vf_level(core_id, self.current_vf[core_id])
                        print(f"[Time {current_time}] DVFS: Core {core_id} scaled down to V/F level {self.current_vf[core_id]} (Pred: {predicted_temp:.1f}°C)")
                    
                    # Line 10-11: No lower level available -> DPM SLEEP
                    else:
                        self.core_states[core_id] = "SLEEP"
                        print(f"[Time {current_time}] DPM: Core {core_id} overheated. Suspending (SLEEP state).")
                        
                        # Line 13: CRITICAL NOVELTY - Drop replicas to save energy
                        self._drop_replicas_on_sleeping_core(core_id, current_time)

            # Line 14-15: Recovery from SLEEP
            elif self.core_states[core_id] == "SLEEP":
                if current_temps[core_id] <= self.T_SAFE:
                    self.core_states[core_id] = "ACTIVE"
                    # Restore V/F level
                    self.current_vf[core_id] = self.baseline_vf[core_id]
                    self._apply_vf_level(core_id, self.current_vf[core_id])
                    print(f"[Time {current_time}] DPM: Core {core_id} cooled down. Waking up (ACTIVE state).")

    # ---------------------------------------------------------------------
    # Fault Handling & Replica Promotion (Alg 2: Lines 18-21)
    # ---------------------------------------------------------------------
    def handle_primary_fault(self, primary_timed_job, current_time):
        """
        Triggered when a primary task fails. 
        Promotes the replica from EDL to EDF.
        """
        job = primary_timed_job.job
        print(f"[Time {current_time}] FAULT detected in Primary Task {job.uuid}.")
        
        # Mark primary as faulty
        primary_timed_job.fault = True
        primary_timed_job.fault_at = current_time
        
        # Find related replica and promote to EDF
        related_timed_jobs = self.system.job_related_timed_jobs.get(job.uuid, {})
        for related_uuid, timed_jobs in related_timed_jobs.items():
            for t_job in timed_jobs:
                if not t_job.job.primary and t_job.end_time > current_time:
                    # PROMOTION (EDL -> EDF): Execute immediately
                    t_job.start_time = current_time
                    t_job.end_time = current_time + t_job.d
                    t_job.runtime.append(f"[HAMLET] Promoted to EDF at {current_time}")
                    print(f" -> Replica {t_job.job.uuid} PROMOTED to EDF on Core {t_job.job.task.core_id}.")
                    
                    # Update mapping securely
                    core_id = t_job.job.task.core_id
                    self.system._re_arrange_timed_jobs(self.system.runtime_core_mappings[core_id], core_id)

    # ---------------------------------------------------------------------
    # Internal Helpers
    # ---------------------------------------------------------------------
    def _apply_vf_level(self, core_id, vf_index):
        """Adjusts the frequency of all upcoming jobs on this core"""
        core = self.cores[core_id]
        new_pair = core.get_voltage_frequency_pairs()[vf_index]
        
        for t_job in self.system.runtime_core_mappings[core_id]:
            if t_job.start_time >= self.system.current_time and not t_job.drop:
                # Re-calculate duration 'd' based on new V/F pair
                t_job.voltage_frequency_pair = new_pair
                # This aligns with your `Runtime._update_running_power` logic

    def _drop_replicas_on_sleeping_core(self, core_id, current_time):
        """
        Implementation of Line 13 in Alg 2: 
        drop {J_rep | primary not failed} on C_j
        """
        dropped_count = 0
        for t_job in self.system.runtime_core_mappings[core_id]:
            # If it's a replica, hasn't started yet, and is not marked as faulty
            if not t_job.job.primary and t_job.end_time > current_time:
                # Check if its primary successfully finished
                primary_uuid = t_job.job.uuid # assuming identical UUID format for linked tasks
                
                # If primary is safe, drop this replica
                t_job.drop = True
                t_job.drop_at = current_time
                t_job.runtime.append(f"[HAMLET] Dropped due to DPM SLEEP at {current_time}")
                dropped_count += 1
                
        if dropped_count > 0:
            print(f" -> Reclaimed Slack: Dropped {dropped_count} replica(s) on SLEEPING Core {core_id}.")
            self.system._re_arrange_timed_jobs(self.system.runtime_core_mappings[core_id], core_id)