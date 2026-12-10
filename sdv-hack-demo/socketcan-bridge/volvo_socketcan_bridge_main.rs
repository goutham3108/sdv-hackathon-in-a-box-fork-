// SPDX-License-Identifier: Apache-2.0

mod socketcan;

use clap::Parser;
use com_api_gen::{BodyControlModuleServiceInterface, VehicleSpeed};
use score_com::{
    Builder, FindServiceSpecifier, InstanceSpecifier, Interface, LolaRuntimeBuilderImpl, Producer,
    Publisher, Runtime, RuntimeBuilder, SampleContainer, SampleMaybeUninit, SampleMut,
    ServiceDiscovery, Subscriber, Subscription,
};
use score_log as log;
use socketcan::VcanSocket;
use std::error::Error;
use std::io;
use std::path::PathBuf;
use std::thread;
use std::time::Duration;
use stdout_logger::StdoutLoggerBuilder;
use volvo_can_protocol::{VOLVO_SPEEDSET_CAN_ID, decode_speed_set, encode_speed_set};

const DATAPOINT_INSTANCE: &str = "/standard_vehicle_datapoints";
const ACTUATOR_INSTANCE: &str = "/standard_vehicle_actuators";
const SERVICE_DISCOVERY_ATTEMPTS: usize = 100;
const SERVICE_DISCOVERY_DELAY: Duration = Duration::from_millis(100);
const LOOP_DELAY: Duration = Duration::from_millis(10);

#[derive(Parser)]
struct Arguments {
    #[arg(long, default_value = "./etc/socketcan_bridge_lola_config.json")]
    lola_config: PathBuf,
}

fn main() -> Result<(), Box<dyn Error>> {
    StdoutLoggerBuilder::new()
        .show_module(false)
        .show_file(true)
        .show_line(false)
        .set_as_default_logger();

    let args = Arguments::parse();
    let can = VcanSocket::open_with_filters(&[VOLVO_SPEEDSET_CAN_ID])?;
    let mut runtime_builder: LolaRuntimeBuilderImpl = LolaRuntimeBuilderImpl::new();
    runtime_builder.load_config(&args.lola_config);
    let runtime = runtime_builder.build()?;

    run(&runtime, &can)
}

fn run<R: Runtime>(runtime: &R, can: &VcanSocket) -> Result<(), Box<dyn Error>> {
    let producer = runtime
        .producer_builder::<BodyControlModuleServiceInterface>(InstanceSpecifier::new(
            DATAPOINT_INSTANCE,
        )?)
        .build()?
        .offer()?;
    let consumer = find_consumer::<BodyControlModuleServiceInterface, _>(runtime, ACTUATOR_INSTANCE)?;
    let subscription = consumer.vehicle_speed.subscribe(3)?;
    log::info!(
        "Volvo CC_SetSpeed_x2DF bridge ready on vcan0: CAN 0x{:03X} <-> KUKSA Vehicle.ADAS.CruiseControl.SpeedSet",
        VOLVO_SPEEDSET_CAN_ID
    );

    let mut samples = SampleContainer::new(1);
    let mut previous_payload: Option<Vec<u8>> = None;
    loop {
        if let Some(payload) = can.receive_payload(VOLVO_SPEEDSET_CAN_ID)? {
            previous_payload = Some(payload.clone());
            match decode_speed_set(&payload) {
                Ok(Some(speed_kmh)) => {
                    producer
                        .vehicle_speed
                        .allocate()?
                        .write(VehicleSpeed { value: speed_kmh })
                        .send()?;
                    log::info!("KUKSA SpeedSet feedback={} km/h", speed_kmh);
                }
                Ok(None) => log::debug!("Ignoring Volvo CC_SetSpeed_x2DF error/unavailable value"),
                Err(error) => log::error!("Ignoring invalid Volvo CAN frame: {}", error),
            }
        }

        match subscription.try_receive(&mut samples, 1) {
            Ok(0) => {}
            Ok(_) => {
                if let Some(sample) = samples.pop_front() {
                    match encode_speed_set(sample.value, previous_payload.as_deref()) {
                        Ok(payload) => {
                            can.send_payload(VOLVO_SPEEDSET_CAN_ID, &payload)?;
                            previous_payload = Some(payload);
                            log::info!("CAN CC_SetSpeed_x2DF actuation={} km/h", sample.value);
                        }
                        Err(error) => log::error!(
                            "Ignoring invalid KUKSA SpeedSet actuation: {}",
                            error
                        ),
                    }
                }
            }
            Err(error) => log::error!("Could not read KUKSA SpeedSet actuation: {:?}", error),
        }
        thread::sleep(LOOP_DELAY);
    }
}

fn find_consumer<I: Interface + Send, R: Runtime>(
    runtime: &R,
    instance: &str,
) -> Result<I::Consumer<R>, Box<dyn Error>> {
    for _ in 0..SERVICE_DISCOVERY_ATTEMPTS {
        let discovery = runtime.find_service::<I>(FindServiceSpecifier::Specific(
            InstanceSpecifier::new(instance)?,
        ));
        if let Some(builder) = discovery.get_available_instances()?.into_iter().next() {
            return Ok(builder.build()?);
        }
        thread::sleep(SERVICE_DISCOVERY_DELAY);
    }

    Err(io::Error::new(
        io::ErrorKind::NotFound,
        format!("SHM instance {instance} did not appear on LoLa"),
    )
    .into())
}
