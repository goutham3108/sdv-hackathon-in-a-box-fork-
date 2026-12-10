// SPDX-License-Identifier: Apache-2.0

use can_protocol::{
    HORN_FROM_TEST_CAN_ID, HORN_TO_TEST_CAN_ID, SPEED_FROM_TEST_CAN_ID, SPEED_TO_TEST_CAN_ID, decode_horn,
    decode_speed_kmh, encode_horn, encode_speed_kmh,
};
use libc::{self, c_int, c_void};
use std::ffi::CString;
use std::io;
use std::mem::{size_of, zeroed};
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};

const CAN_RAW: c_int = 1;
const SOL_CAN_RAW: c_int = 101;
const CAN_RAW_FILTER: c_int = 1;
const CAN_RAW_RECV_OWN_MSGS: c_int = 4;
const CAN_SFF_MASK: u32 = 0x0000_07ff;
const CAN_EFF_FLAG: u32 = 0x8000_0000;
const CAN_RTR_FLAG: u32 = 0x4000_0000;
const POLL_TIMEOUT_MS: c_int = 100;

#[repr(C, align(8))]
struct CanFrame {
    can_id: u32,
    len: u8,
    pad: u8,
    res0: u8,
    len8_dlc: u8,
    data: [u8; 8],
}

#[repr(C)]
struct SockAddrCan {
    family: libc::sa_family_t,
    ifindex: c_int,
    addr: [u8; 8],
}

#[repr(C)]
struct CanFilter {
    can_id: u32,
    can_mask: u32,
}

pub struct VcanSocket {
    fd: OwnedFd,
}

impl VcanSocket {
    pub fn open() -> io::Result<Self> {
        Self::open_with_filters(&[HORN_FROM_TEST_CAN_ID])
    }

    pub fn open_with_filters(can_ids: &[u32]) -> io::Result<Self> {
        if can_ids.is_empty() || can_ids.iter().any(|id| id & !CAN_SFF_MASK != 0) {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "SocketCAN filters must contain standard 11-bit CAN identifiers",
            ));
        }
        let interface = CString::new("vcan0").expect("static interface name");
        let ifindex = unsafe { libc::if_nametoindex(interface.as_ptr()) };
        if ifindex == 0 {
            return Err(io::Error::new(
                io::ErrorKind::NotFound,
                "vcan0 is unavailable; create and bring up the Linux vcan0 interface",
            ));
        }

        let raw_fd =
            unsafe { libc::socket(libc::AF_CAN, libc::SOCK_RAW | libc::SOCK_CLOEXEC, CAN_RAW) };
        if raw_fd < 0 {
            return Err(io::Error::last_os_error());
        }
        let fd = unsafe { OwnedFd::from_raw_fd(raw_fd) };
        let address = SockAddrCan {
            family: libc::AF_CAN as libc::sa_family_t,
            ifindex: ifindex as c_int,
            addr: [0; 8],
        };
        let result = unsafe {
            libc::bind(
                fd.as_raw_fd(),
                &address as *const SockAddrCan as *const libc::sockaddr,
                size_of::<SockAddrCan>() as libc::socklen_t,
            )
        };
        if result < 0 {
            return Err(io::Error::last_os_error());
        }

        let filters = can_ids
            .iter()
            .map(|can_id| CanFilter {
                can_id: *can_id,
                can_mask: CAN_SFF_MASK | CAN_EFF_FLAG | CAN_RTR_FLAG,
            })
            .collect::<Vec<_>>();
        let filter_result = unsafe {
            libc::setsockopt(
                fd.as_raw_fd(),
                SOL_CAN_RAW,
                CAN_RAW_FILTER,
                filters.as_ptr() as *const c_void,
                (size_of::<CanFilter>() * filters.len()) as libc::socklen_t,
            )
        };
        if filter_result < 0 {
            return Err(io::Error::last_os_error());
        }

        let receive_own_messages: c_int = 0;
        set_socket_option(
            fd.as_raw_fd(),
            SOL_CAN_RAW,
            CAN_RAW_RECV_OWN_MSGS,
            &receive_own_messages,
        )?;

        Ok(Self { fd })
    }

    pub fn send_speed(&self, speed_kmh: f32) -> io::Result<()> {
        let payload = encode_speed_kmh(speed_kmh)
            .map_err(|error| io::Error::new(io::ErrorKind::InvalidInput, error))?;
        self.send_payload(SPEED_TO_TEST_CAN_ID, &payload)
    }

    pub fn send_horn(&self, active: bool) -> io::Result<()> {
        let payload = encode_horn(active)
            .map_err(|error| io::Error::new(io::ErrorKind::InvalidInput, error))?;
        self.send_payload(HORN_TO_TEST_CAN_ID, &payload)
    }

    pub fn send_payload(&self, can_id: u32, payload: &[u8]) -> io::Result<()> {
        if can_id > CAN_SFF_MASK || payload.len() > 8 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "SocketCAN frame must use an 11-bit ID and at most eight data bytes",
            ));
        }
        let mut frame = CanFrame {
            can_id,
            len: payload.len() as u8,
            pad: 0,
            res0: 0,
            len8_dlc: 0,
            data: [0; 8],
        };
        frame.data[..payload.len()].copy_from_slice(&payload);

        let written = unsafe {
            libc::write(
                self.fd.as_raw_fd(),
                &frame as *const CanFrame as *const c_void,
                size_of::<CanFrame>(),
            )
        };
        if written != size_of::<CanFrame>() as isize {
            return Err(if written < 0 {
                io::Error::last_os_error()
            } else {
                io::Error::new(io::ErrorKind::WriteZero, "incomplete SocketCAN frame write")
            });
        }
        Ok(())
    }

    pub fn receive_speed_response(&self) -> io::Result<Option<f32>> {
        let Some(frame) = self.receive_frame(SPEED_FROM_TEST_CAN_ID)? else {
            return Ok(None);
        };
        if frame.len != 4 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "Vehicle.Speed response must contain exactly four CAN bytes",
            ));
        }
        decode_speed_kmh(&frame.data[..4])
            .map(Some)
            .map_err(|error| io::Error::new(io::ErrorKind::InvalidData, error))
    }

    pub fn receive_horn_feedback(&self) -> io::Result<Option<bool>> {
        let Some(frame) = self.receive_frame(HORN_FROM_TEST_CAN_ID)? else {
            return Ok(None);
        };
        let payload = frame.data.get(..usize::from(frame.len)).ok_or_else(|| {
            io::Error::new(
                io::ErrorKind::InvalidData,
                "CAN payload exceeds eight bytes",
            )
        })?;
        decode_horn(payload)
            .map(Some)
            .map_err(|error| io::Error::new(io::ErrorKind::InvalidData, error))
    }

    pub fn receive_payload(&self, can_id: u32) -> io::Result<Option<Vec<u8>>> {
        let Some(frame) = self.receive_frame(can_id)? else {
            return Ok(None);
        };
        let payload = frame.data.get(..usize::from(frame.len)).ok_or_else(|| {
            io::Error::new(
                io::ErrorKind::InvalidData,
                "CAN payload exceeds eight bytes",
            )
        })?;
        Ok(Some(payload.to_vec()))
    }

    fn receive_frame(&self, expected_id: u32) -> io::Result<Option<CanFrame>> {
        let mut descriptor = libc::pollfd {
            fd: self.fd.as_raw_fd(),
            events: libc::POLLIN,
            revents: 0,
        };
        let ready = unsafe { libc::poll(&mut descriptor, 1, POLL_TIMEOUT_MS) };
        if ready == 0 {
            return Ok(None);
        }
        if ready < 0 {
            let error = io::Error::last_os_error();
            if error.kind() == io::ErrorKind::Interrupted {
                return Ok(None);
            }
            return Err(error);
        }
        if descriptor.revents & libc::POLLIN == 0 {
            return Ok(None);
        }

        let mut frame: CanFrame = unsafe { zeroed() };
        let received = unsafe {
            libc::read(
                self.fd.as_raw_fd(),
                &mut frame as *mut CanFrame as *mut c_void,
                size_of::<CanFrame>(),
            )
        };
        if received < 0 {
            let error = io::Error::last_os_error();
            if error.kind() == io::ErrorKind::WouldBlock
                || error.kind() == io::ErrorKind::Interrupted
            {
                return Ok(None);
            }
            return Err(error);
        }
        if received != size_of::<CanFrame>() as isize
            || frame.can_id & (CAN_EFF_FLAG | CAN_RTR_FLAG) != 0
            || frame.can_id & CAN_SFF_MASK != expected_id
        {
            return Ok(None);
        }
        Ok(Some(frame))
    }
}

fn set_socket_option<T>(fd: c_int, level: c_int, option: c_int, value: &T) -> io::Result<()> {
    let result = unsafe {
        libc::setsockopt(
            fd,
            level,
            option,
            value as *const T as *const c_void,
            size_of::<T>() as libc::socklen_t,
        )
    };
    if result < 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}
