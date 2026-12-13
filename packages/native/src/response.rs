// Copyright (c) 2026 Aether contributors.
// Version: 0.1.0

use bytes::Bytes;
use http_body_util::Full;
use hyper::header::{HeaderName, HeaderValue};
use hyper::{Response, StatusCode};

pub type HeaderPairs = Vec<(Vec<u8>, Vec<u8>)>;
pub type ResponsePayload = (u16, HeaderPairs, Vec<u8>);

pub const JSON_CT_BYTES: &[u8] = b"application/json; charset=utf-8";

#[inline]
pub fn build_hyper_response(
    status: u16,
    headers: HeaderPairs,
    body: Vec<u8>,
) -> Response<Full<Bytes>> {
    let mut resp = Response::new(Full::new(Bytes::from(body)));
    *resp.status_mut() = StatusCode::from_u16(status).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR);
    if headers.len() == 1 && headers[0].0 == b"content-type" && headers[0].1 == JSON_CT_BYTES {
        resp.headers_mut().insert(
            hyper::header::CONTENT_TYPE,
            HeaderValue::from_static("application/json; charset=utf-8"),
        );
        return resp;
    }
    for (name, value) in headers {
        if let (Ok(hn), Ok(hv)) = (
            HeaderName::from_bytes(&name),
            HeaderValue::from_bytes(&value),
        ) {
            resp.headers_mut().append(hn, hv);
        }
    }
    resp
}

#[inline]
pub fn status_text_response(status: StatusCode, body: &'static [u8]) -> Response<Full<Bytes>> {
    let mut resp = Response::new(Full::new(Bytes::from_static(body)));
    *resp.status_mut() = status;
    resp
}
