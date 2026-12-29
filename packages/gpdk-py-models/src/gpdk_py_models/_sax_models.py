"""GPDK-owned analytical models ported from SAX fixed-port optical laws.

Copyright 2025 Floris Laporte. Licensed under Apache-2.0; see LICENSE-SAX.
Modified for GPDK: fixed optical port names and no SAX imports/decorators.
MMI spectral response follows SAX main commit 4cd9c77, which removed
batch-dependent normalization. RF models and callable factories are excluded.
"""

from __future__ import annotations

import jax.numpy as jnp


def _reciprocal(scattering):
    return {**scattering, **{(b, a): value for (a, b), value in scattering.items()}}


def straight(*, wl=1.55, wl0=1.55, neff=2.34, ng=3.4, length=10.0, loss_dB_cm=0.0):
    """Return dispersive two-port transmission; wavelengths and length are in µm."""
    wl = jnp.asarray(wl)
    effective_index = neff - (wl - wl0) * (ng - neff) / wl0
    phase = 2 * jnp.pi * effective_index * length / wl
    amplitude = jnp.asarray(10 ** (-1e-4 * loss_dB_cm * length / 20), dtype=complex)
    return _reciprocal({("o1", "o2"): amplitude * jnp.exp(1j * phase)})


def _mmi_amp(wl=1.55, wl0=1.55, fwhm=0.2, loss_dB=0.3):
    maximum = 10 ** (-abs(loss_dB) / 20)
    frequency = 1 / jnp.asarray(wl)
    center = 1 / wl0
    width = 1 / (wl0 - fwhm / 2) - 1 / (wl0 + fwhm / 2)
    sigma = width / (2 * jnp.sqrt(2 * jnp.log(2)))
    response = jnp.exp(-((frequency - center) ** 2) / (2 * sigma**2))
    # SAX main evaluates each wavelength independently (gdsfactory/sax#143).
    return jnp.asarray(maximum * response)


def mmi1x2(wl=1.55, wl0=1.55, fwhm=0.2, loss_dB=0.3):
    """Return the reciprocal dispersive 1x2 MMI scattering dictionary."""
    transmission = _mmi_amp(wl, wl0, fwhm, loss_dB) / 2**0.5
    return _reciprocal({("o1", "o2"): transmission, ("o1", "o3"): transmission})


def mmi2x2(
    wl=1.55,
    wl0=1.55,
    fwhm=0.2,
    loss_dB=0.3,
    shift=0.0,
    loss_dB_cross=None,
    loss_dB_thru=None,
    splitting_ratio_cross=0.5,
    splitting_ratio_thru=0.5,
):
    """Return the reciprocal 2x2 MMI with SAX's through/cross port ordering."""
    thru_loss = loss_dB if loss_dB_thru is None else loss_dB_thru
    cross_loss = loss_dB if loss_dB_cross is None else loss_dB_cross
    thru = _mmi_amp(wl, wl0, fwhm, thru_loss) * splitting_ratio_thru**0.5
    cross = (
        1j * _mmi_amp(wl, wl0 + shift, fwhm, cross_loss) * splitting_ratio_cross**0.5
    )
    return _reciprocal(
        {
            ("o1", "o3"): thru,
            ("o1", "o4"): cross,
            ("o2", "o3"): cross,
            ("o2", "o4"): thru,
        }
    )


def crossing_ideal(wl=1.55):
    """Return unity crossing transmission with the existing optical port pairs."""
    one = jnp.ones_like(jnp.asarray(wl))
    return _reciprocal({("o1", "o3"): one, ("o2", "o4"): one})


def grating_coupler(
    *, wl=1.55, wl0=1.55, loss=0.0, reflection=0.0, reflection_fiber=0.0, bandwidth=0.04
):
    """Return Gaussian fiber-chip coupling, retaining both reflection coefficients."""
    wl = jnp.asarray(wl)
    one = jnp.ones_like(wl)
    amplitude = jnp.asarray(10 ** (-loss / 20)) * one
    sigma = jnp.asarray(bandwidth / (2 * jnp.sqrt(2 * jnp.log(2)))) * one
    transmission = amplitude * jnp.exp(-((wl - wl0 * one) ** 2) / (4 * sigma**2))
    return _reciprocal(
        {
            ("o1", "o1"): jnp.asarray(reflection) * one,
            ("o1", "o2"): transmission,
            ("o2", "o2"): jnp.asarray(reflection_fiber) * one,
        }
    )


def attenuator(*, wl=1.55, loss=0.0):
    one = jnp.ones_like(jnp.asarray(wl))
    transmission = jnp.asarray(10 ** (-loss / 20), dtype=complex) * one
    return _reciprocal({("o1", "o2"): transmission})


def phase_shifter(wl=1.55, neff=2.34, voltage=0, length=10, loss=0.0):
    phase = 2 * jnp.pi * neff * length / wl + voltage * jnp.pi
    amplitude = jnp.asarray(10 ** (-loss * length / 20), dtype=complex)
    return _reciprocal({("o1", "o2"): amplitude * jnp.exp(1j * phase)})


def bend(wl=1.55, wl0=1.55, neff=2.34, ng=3.4, length=10.0, loss_dB_cm=0.1):
    return straight(
        wl=wl, wl0=wl0, neff=neff, ng=ng, length=length, loss_dB_cm=loss_dB_cm
    )


def splitter_ideal(*, wl=1.55, coupling=0.5):
    one = jnp.ones_like(jnp.asarray(wl))
    kappa = jnp.asarray(coupling**0.5) * one
    tau = jnp.asarray((1 - coupling) ** 0.5) * one
    return _reciprocal({("o1", "o2"): kappa, ("o1", "o3"): tau})


def coupler_ideal(*, wl=1.55, coupling=0.5):
    one = jnp.ones_like(jnp.asarray(wl))
    kappa = jnp.asarray(coupling**0.5) * one
    tau = jnp.asarray((1 - coupling) ** 0.5) * one
    return _reciprocal(
        {
            ("o1", "o3"): 1j * kappa,
            ("o1", "o4"): tau,
            ("o2", "o3"): tau,
            ("o2", "o4"): 1j * kappa,
        }
    )


def coupler(
    *,
    wl=1.55,
    wl0=1.55,
    length=0.0,
    coupling0=0.2,
    dk1=1.2435,
    dk2=5.3022,
    dn=0.02,
    dn1=0.1169,
    dn2=0.4821,
):
    dwl = wl - wl0
    delta_n = dn + dn1 * dwl + 0.5 * dn2 * dwl**2
    kappa0 = coupling0 + dk1 * dwl + 0.5 * dk2 * dwl**2
    angle = kappa0 + jnp.pi * delta_n * length / wl
    tau = jnp.cos(angle)
    kappa = -jnp.sin(angle)
    return _reciprocal(
        {
            ("o1", "o3"): 1j * kappa,
            ("o1", "o4"): tau,
            ("o2", "o3"): tau,
            ("o2", "o4"): 1j * kappa,
        }
    )


def mmi1x2_ideal(wl=1.55):
    return splitter_ideal(wl=wl, coupling=0.5)


def mmi2x2_ideal(*, wl=1.55):
    return coupler_ideal(wl=wl, coupling=0.5)


def isolator(*, wl=1.55, insertion_loss_dB=0.0, isolation_dB=40.0):
    one = jnp.ones_like(jnp.asarray(wl))
    forward = jnp.asarray(10 ** (-insertion_loss_dB / 20), dtype=complex) * one
    backward = jnp.asarray(10 ** (-isolation_dB / 20), dtype=complex) * one
    return {("o1", "o2"): forward, ("o2", "o1"): backward}


def circulator(*, wl=1.55, insertion_loss_dB=0.0, isolation_dB=40.0):
    one = jnp.ones_like(jnp.asarray(wl))
    forward = jnp.asarray(10 ** (-insertion_loss_dB / 20), dtype=complex) * one
    isolated = jnp.asarray(10 ** (-isolation_dB / 20), dtype=complex) * one
    return {
        ("o1", "o2"): forward,
        ("o2", "o3"): forward,
        ("o3", "o1"): forward,
        ("o2", "o1"): isolated,
        ("o3", "o2"): isolated,
        ("o1", "o3"): isolated,
    }


def reflector(*, wl=1.55, reflection=0.5, loss_dB=0.0):
    one = jnp.ones_like(jnp.asarray(wl))
    loss_amp = jnp.asarray(10 ** (-loss_dB / 20), dtype=complex) * one
    reflected = jnp.asarray(reflection**0.5, dtype=complex) * loss_amp
    transmitted = jnp.asarray((1 - reflection) ** 0.5, dtype=complex) * loss_amp
    return _reciprocal(
        {
            ("o1", "o1"): reflected,
            ("o1", "o2"): transmitted,
            ("o2", "o2"): reflected,
        }
    )


def mirror(*, wl=1.55, reflection=1.0, loss_dB=0.0):
    return reflector(wl=wl, reflection=reflection, loss_dB=loss_dB)


def terminator(*, wl=1.55, reflection=0.0):
    one = jnp.ones_like(jnp.asarray(wl))
    reflected = jnp.asarray(reflection**0.5, dtype=complex) * one
    return {("o1", "o1"): reflected}


def ideal_probe(wl=1.55):
    one = jnp.ones_like(jnp.asarray(wl))
    zero = jnp.zeros_like(jnp.asarray(wl))
    return {
        ("in", "out"): one,
        ("out", "in"): one,
        ("in", "tap_fwd"): one,
        ("tap_fwd", "in"): one,
        ("out", "tap_bwd"): one,
        ("tap_bwd", "out"): one,
        ("tap_fwd", "tap_bwd"): zero,
        ("tap_bwd", "tap_fwd"): zero,
        ("tap_fwd", "out"): zero,
        ("tap_bwd", "in"): zero,
        ("in", "in"): zero,
        ("out", "out"): zero,
        ("tap_fwd", "tap_fwd"): zero,
        ("tap_bwd", "tap_bwd"): zero,
    }
