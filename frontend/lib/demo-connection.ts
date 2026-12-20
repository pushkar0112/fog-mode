import { localISODate } from "@/lib/format";

export function demonstrationPayload(delay = 45) {
  // Today's date in IST, with an illustrative 11:30 arrival and 13:00 departure.
  const day = localISODate();
  return {
    first_train_number: "FM1001",
    connecting_train_number: "FM2001",
    interchange_station_code: "MAS",
    interchange_station_name: "MGR Chennai Central",
    first_train_scheduled_arrival: `${day}T11:30:00+05:30`,
    first_delay_minutes: delay,
    connecting_scheduled_departure: `${day}T13:00:00+05:30`,
    connecting_delay_minutes: 0,
    data_source: "simulated",
    is_live: false,
    provider_confidence: 0.9,
    passengers: [
      {
        label: "Passenger A",
        profile_type: "individual",
        walking_minutes: 12,
        boarding_allowance_minutes: 10,
        safety_buffer_minutes: 8,
      },
      {
        label: "Passenger B",
        profile_type: "heavy_luggage",
        walking_minutes: 30,
        boarding_allowance_minutes: 10,
        safety_buffer_minutes: 8,
        heavy_luggage: true,
      },
    ],
  };
}
