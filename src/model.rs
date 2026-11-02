#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct ModelResult {
    pub confidence: f32,
    pub inference_time_ms: i32,
    pub label_index: i32,
}

pub const LABELS: [&str; 3] = ["dingin", "lembap", "normal"];

impl ModelResult {
    pub fn label_name(&self) -> &'static str {
        if self.label_index >= 0 && (self.label_index as usize) < LABELS.len() {
            LABELS[self.label_index as usize]
        } else {
            "unknown"
        }
    }
}

extern "C" {
    fn model_classify(features: *const f32, features_len: i32) -> ModelResult;
}

pub fn classify(features: &[f32]) -> ModelResult {
    unsafe { model_classify(features.as_ptr(), features.len() as i32) }
}