// SPDX-License-Identifier: Apache-2.0

mod horn_shm;
mod socketcan;

use horn_shm::{BodyControlModuleRxInterface, BodyControlModuleTxInterface, HighBeamState};

use can_protocol::SPEED_FROM_TEST_CAN_ID;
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

const BODY_CONTROL_DATAPOINT_INSTANCE: &str = "/standard_vehicle_datapoints";
const HORN_TX_INSTANCE: &str = "/body_control_module/local_tx";
const HORN_RX_INSTANCE: &str = "/body_control_module/network_rx";
const CAN_SPEED_RETURN_INSTANCE: &str = "/can_vehicle_datapoints";
const SERVICE_DISCOVERY_ATTEMPTS: usize = 100;
const SERVICE_DISCOVERY_DELAY: Duration = Duration::from_millis(100);
const LOOP_DELAY: Duration = Duration::from_millis(10);

#[derive(Parser)]
struct Arguments {
    #[arg(long, default_value = "./etc/socketcan_bridge_lola_config.json")]
    lola_config: PathBuf,

    #[arg(long)]
    sample_source: bool,
}

fn main() -> Result<(), Box<dyn Error>> {
    StdoutLoggerBuilder::new()
        .show_module(false)
        .show_file(true)
        .show_line(false)
        .set_as_default_logger();

    let args = Arguments::parse();
    let can = VcanSocket::open()?;
    let mut runtime_builder: LolaRuntimeBuilderImpl = LolaRuntimeBuilderImpl::new();
    runtime_builder.load_config(&args.lola_config);
    let runtime = runtime_builder.build()?;

    if args.sample_source {
        run_sample_source(&runtime, &can)
    } else {
        run_horn(&runtime, &can)
    }
}

fn run_horn<R: Runtime>(runtime: &R, can: &VcanSocket) -> Result<(), Box<dyn Error>> {
    let producer = runtime
        .producer_builder::<BodyControlModuleRxInterface>(InstanceSpecifier::new(HORN_RX_INSTANCE)?)
        .build()?
        .offer()?;
    let consumer = find_consumer::<BodyControlModuleTxInterface, _>(runtime, HORN_TX_INSTANCE)?;
    let subscription = consumer.horn_state.subscribe(3)?;
    log::info!("SocketCAN bridge ready on vcan0: horn target 0x321; horn feedback 0x322");
    let mut samples = SampleContainer::new(1);
    loop {
        match subscription.try_receive(&mut samples, 1) {
            Ok(0) => {}
            Ok(_) => {
                if let Some(sample) = samples.pop_front() {
                    let active = sample.boolean()?;
                    can.send_horn(active)?;
                    log::info!("CAN 0x321 horn target={}", active);
                }
            }
            Err(error) => log::error!("Could not read horn target from LoLa: {:?}", error),
        }
        if let Some(active) = can.receive_horn_feedback()? {
            producer
                .horn_state
                .allocate()?
                .write(HighBeamState { value: active })
                .send()?;
            log::info!("LoLa horn current value={}", active);
        }
        thread::sleep(LOOP_DELAY);
    }
}

fn run_sample_source<R: Runtime>(runtime: &R, can: &VcanSocket) -> Result<(), Box<dyn Error>> {
    let producer = runtime
        .producer_builder::<BodyControlModuleServiceInterface>(InstanceSpecifier::new(
            CAN_SPEED_RETURN_INSTANCE,
        )?)
        .build()?
        .offer()?;

    let body_control_consumer = find_consumer::<BodyControlModuleServiceInterface, _>(
        runtime,
        BODY_CONTROL_DATAPOINT_INSTANCE,
    )?;
    let speed_subscription = body_control_consumer.vehicle_speed.subscribe(3)?;
    log::info!(
        "SocketCAN bridge ready on vcan0: sample speed to CAN 0x321; speed feedback CAN 0x{:03X} to shared memory",
        SPEED_FROM_TEST_CAN_ID
    );

    let mut samples = SampleContainer::new(1);
    loop {
        match speed_subscription.try_receive(&mut samples, 1) {
            Ok(0) => {}
            Ok(_) => {
                if let Some(sample) = samples.pop_front() {
                    if let Err(error) = can.send_speed(sample.value) {
                        log::error!(
                            "Could not publish Vehicle.Speed to vcan0: {}",
                            error.to_string()
                        );
                    } else {
                        log::info!("CAN 0x321 Vehicle.Speed={} km/h", sample.value);
                    }
                }
            }
            Err(error) => log::error!("Could not read Vehicle.Speed from LoLa: {:?}", error),
        }

        if let Some(speed) = can.receive_speed_response()? {
            producer
                .vehicle_speed
                .allocate()?
                .write(VehicleSpeed { value: speed })
                .send()?;
            log::info!("LoLa Vehicle.Speed response={} km/h", speed);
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
