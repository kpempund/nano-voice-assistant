//! The two recognizers, of which one at a time is in memory.

use std::fs;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::Instant;

use anyhow::{anyhow, bail, Context, Result};
use typhoon_asr::poopey::{boost::SCORE, PoopeyModel};
use typhoon_asr::Model;

pub const SAMPLE_RATE: usize = 16_000;
/// The model names the agent uses, and their folders. The first is the default.
pub const MODELS: [(&str, &str); 2] = [
    ("typhoon", "typhoon-asr-realtime"),
    ("poopeyasr", "paxa-poopeyasr-50m"),
];
const LAST_MODEL: &str = ".last-model";

pub trait Transcribe: Send + Sync {
    /// `samples` is mono audio at `SAMPLE_RATE`; `boost` is a list of words to listen for.
    fn transcribe(&self, samples: &[f32], boost: &[String]) -> Result<String>;
}

pub struct Typhoon(Model);

impl Typhoon {
    pub fn load(dir: &Path) -> Result<Self> {
        Ok(Self(Model::load(dir)?))
    }
}

impl Transcribe for Typhoon {
    fn transcribe(&self, samples: &[f32], _boost: &[String]) -> Result<String> {
        Ok(self.0.transcribe(samples)?.text.trim().to_string())
    }
}

pub struct Poopey(PoopeyModel);

impl Poopey {
    pub fn load(dir: &Path) -> Result<Self> {
        Ok(Self(PoopeyModel::load(dir)?))
    }
}

impl Transcribe for Poopey {
    fn transcribe(&self, samples: &[f32], boost: &[String]) -> Result<String> {
        let words = (!boost.is_empty()).then(|| self.0.word_boost(boost, SCORE));
        Ok(self.0.recognize(samples, words.as_ref())?.text)
    }
}

fn load(name: &str, dir: &Path) -> Result<Box<dyn Transcribe>> {
    Ok(match name {
        "typhoon" => Box::new(Typhoon::load(dir)?),
        "poopeyasr" => Box::new(Poopey::load(dir)?),
        _ => bail!("unknown model {name}"),
    })
}

/// Physical cores, at most 8: more threads than that only wait for each other.
pub fn threads() -> usize {
    num_cpus::get_physical().clamp(1, 8)
}

type Load = fn(&str, &Path) -> Result<Box<dyn Transcribe>>;

/// Keeps the model used last in memory, and swaps it when another is asked for.
pub struct Host {
    dir: PathBuf,
    load: Load,
    current: Mutex<Option<(String, Box<dyn Transcribe>)>>,
}

impl Host {
    pub fn new(dir: &Path) -> Result<Self> {
        let host = Self::with_loader(dir, load);
        if host.installed().is_empty() {
            bail!(
                "no speech model in {}. Run services/asr-rs/export-model.ps1",
                dir.display()
            );
        }
        Ok(host)
    }

    fn with_loader(dir: &Path, load: Load) -> Self {
        Self {
            dir: dir.to_path_buf(),
            load,
            current: Mutex::new(None),
        }
    }

    pub fn installed(&self) -> Vec<String> {
        let there = |folder: &str| self.dir.join(folder).join("model.safetensors").is_file();
        let names = MODELS.iter().filter(|(_, folder)| there(folder));
        names.map(|(name, _)| name.to_string()).collect()
    }

    /// The model used last, or else the first one there is.
    pub fn remembered(&self) -> Option<String> {
        let last = fs::read_to_string(self.dir.join(LAST_MODEL)).unwrap_or_default();
        let installed = self.installed();
        let found = installed.iter().find(|name| *name == last.trim());
        found.or(installed.first()).cloned()
    }

    pub fn transcribe(&self, name: &str, samples: &[f32], boost: &[String]) -> Result<String> {
        let mut current = self.current.lock().unwrap_or_else(|poisoned| {
            // The model panicked, so its state is not to be trusted: load it again.
            self.current.clear_poison();
            let mut current = poisoned.into_inner();
            *current = None;
            current
        });
        if current.as_ref().is_none_or(|(loaded, _)| loaded != name) {
            *current = None; // first, so that the two are never in memory together
            *current = Some((name.to_string(), self.start(name)?));
        }
        let (_, model) = current.as_ref().ok_or_else(|| anyhow!("no model"))?;
        model.transcribe(samples, boost)
    }

    fn start(&self, name: &str) -> Result<Box<dyn Transcribe>> {
        let started = Instant::now();
        let folder = MODELS.iter().find(|(known, _)| *known == name);
        let (_, folder) = folder.ok_or_else(|| anyhow!("unknown model {name}"))?;
        let dir = self.dir.join(folder);
        let model = (self.load)(name, &dir).with_context(|| {
            format!(
                "{} did not load. Run services/asr-rs/export-model.ps1",
                dir.display()
            )
        })?;
        // The first call is much slower.
        model.transcribe(&vec![0.0; 2 * SAMPLE_RATE], &[])?;
        println!("{name} ready in {:.1} s", started.elapsed().as_secs_f32());
        if let Err(error) = fs::write(self.dir.join(LAST_MODEL), name) {
            eprintln!("could not remember the model: {error}");
        }
        Ok(model)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};

    fn folder(name: &str, models: &[&str]) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("nano-asr-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        for model in models {
            fs::create_dir_all(dir.join(model)).unwrap();
            fs::write(dir.join(model).join("model.safetensors"), "").unwrap();
        }
        dir
    }

    const BOTH: [&str; 2] = ["typhoon-asr-realtime", "paxa-poopeyasr-50m"];

    #[test]
    fn says_what_to_run_when_there_is_no_model() {
        let dir = folder("none", &[]);
        let error = Host::new(&dir).err().unwrap().to_string();
        assert!(error.contains(&dir.display().to_string()) && error.contains("export-model.ps1"));
    }

    #[test]
    fn says_what_to_run_when_a_model_is_broken() {
        let dir = folder("broken", &BOTH);
        let host = Host::new(&dir).unwrap();
        for (name, model) in [("typhoon", BOTH[0]), ("poopeyasr", BOTH[1])] {
            let error = format!("{:#}", host.transcribe(name, &[], &[]).unwrap_err());
            assert!(error.contains(model) && error.contains("export-model.ps1"), "{error}");
        }
    }

    static ALIVE: AtomicUsize = AtomicUsize::new(0);
    static LOADS: AtomicUsize = AtomicUsize::new(0);

    struct Fake(String);

    impl Drop for Fake {
        fn drop(&mut self) {
            ALIVE.fetch_sub(1, Ordering::SeqCst);
        }
    }

    impl Transcribe for Fake {
        fn transcribe(&self, _: &[f32], boost: &[String]) -> Result<String> {
            assert!(boost.is_empty(), "a bug in the model");
            Ok(self.0.clone())
        }
    }

    fn fake(name: &str, _: &Path) -> Result<Box<dyn Transcribe>> {
        assert_eq!(ALIVE.fetch_add(1, Ordering::SeqCst), 0, "two models in memory");
        LOADS.fetch_add(1, Ordering::SeqCst);
        Ok(Box::new(Fake(name.to_string())))
    }

    #[test]
    fn keeps_one_model_remembers_it_and_survives_a_panic() {
        let dir = folder("swap", &BOTH);
        let host = Host::with_loader(&dir, fake);
        assert_eq!(host.remembered().unwrap(), "typhoon");
        for name in ["typhoon", "typhoon", "poopeyasr"] {
            assert_eq!(host.transcribe(name, &[], &[]).unwrap(), name);
        }
        assert_eq!(LOADS.load(Ordering::SeqCst), 2);
        assert_eq!(host.remembered().unwrap(), "poopeyasr");

        let boost = ["x".to_string()];
        let panicked = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            host.transcribe("poopeyasr", &[], &boost)
        }));
        assert!(panicked.is_err());
        assert_eq!(host.transcribe("poopeyasr", &[], &[]).unwrap(), "poopeyasr");
        assert_eq!(LOADS.load(Ordering::SeqCst), 3);

        fs::remove_dir_all(dir.join(BOTH[1])).unwrap();
        assert_eq!(host.remembered().unwrap(), "typhoon", "its weights are gone");
    }
}
