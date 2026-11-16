using System.Text.Json.Serialization;

namespace TravelCoreClient.Models
{
    public sealed class BookingTourDto
    {
        [JsonPropertyName("id")] public int Id { get; set; }
        [JsonPropertyName("name")] public string Name { get; set; } = "";
        [JsonPropertyName("country_id")] public int CountryId { get; set; }
        [JsonPropertyName("duration_days")] public int DurationDays { get; set; }
        [JsonPropertyName("base_price")] public decimal BasePrice { get; set; }
        [JsonPropertyName("is_active")] public bool IsActive { get; set; }
        [JsonPropertyName("type")] public string Type { get; set; } = "";
        [JsonPropertyName("start_date")] public DateTime StartDate { get; set; }
        [JsonPropertyName("end_date")] public DateTime EndDate { get; set; }

        [JsonIgnore]
        public string DisplayName =>
            $"{Name} · {BasePrice:0.00} RUB · {StartDate:dd.MM.yyyy} – {EndDate:dd.MM.yyyy}";
    }

    public sealed class BookingHotelDto
    {
        [JsonPropertyName("id")] public int Id { get; set; }
        [JsonPropertyName("name")] public string Name { get; set; } = "";
        [JsonPropertyName("city")] public string City { get; set; } = "";
        [JsonPropertyName("stars")] public int Stars { get; set; }
        [JsonPropertyName("price_per_night")] public decimal PricePerNight { get; set; }
        [JsonPropertyName("is_active")] public bool IsActive { get; set; }

        [JsonIgnore]
        public string DisplayName =>
            $"{Name}, {City} · {Stars}★ · {PricePerNight:0.00} RUB/ночь";
    }

    public sealed class BookingHotelChoice
    {
        public BookingHotelDto? Hotel { get; init; }
        public string DisplayName => Hotel?.DisplayName ?? "Без отеля";
    }

    public sealed class BookingHotelPageDto
    {
        [JsonPropertyName("items")] public List<BookingHotelDto> Items { get; set; } = new();
    }

    public sealed class FlightSearchRequestDto
    {
        [JsonPropertyName("origin")] public string Origin { get; set; } = "";
        [JsonPropertyName("destination")] public string Destination { get; set; } = "";
        [JsonPropertyName("departure_date")] public DateOnly DepartureDate { get; set; }
        [JsonPropertyName("cabin_class")] public string CabinClass { get; set; } = "economy";
        [JsonPropertyName("currency")] public string Currency { get; set; } = "RUB";
        [JsonPropertyName("limit")] public int Limit { get; set; } = 20;
        [JsonPropertyName("passenger_count")] public int PassengerCount { get; set; } = 1;   // новое
    }

    public sealed class FlightSearchResponseDto
    {
        [JsonPropertyName("offers")] public List<FlightOfferDto> Offers { get; set; } = new();
        [JsonPropertyName("providers")] public List<FlightProviderStatusDto> Providers { get; set; } = new();
        [JsonPropertyName("warnings")] public List<string> Warnings { get; set; } = new();
    }

    public sealed class FlightProviderStatusDto
    {
        [JsonPropertyName("provider")] public string Provider { get; set; } = "";
        [JsonPropertyName("status")] public string Status { get; set; } = "";
        [JsonPropertyName("result_count")] public int ResultCount { get; set; }
        [JsonPropertyName("message")] public string? Message { get; set; }
    }
    public sealed class BookingTravelerRequestDto
    {
        [JsonPropertyName("client_id")] public int ClientId { get; set; }
    }
    public sealed class FlightRowViewModel
    {
        public FlightOfferDto Offer { get; }

        public FlightRowViewModel(FlightOfferDto offer) => Offer = offer;

        private FlightItineraryDto? Outbound => Offer.Itineraries.FirstOrDefault();

        public string Route => $"{Outbound?.Origin ?? "?"} → {Outbound?.Destination ?? "?"}";
        public DateOnly? DepartureDate => Outbound?.DepartureDate;
        public string Carrier => string.IsNullOrWhiteSpace(Offer.Carrier) ? "—" : Offer.Carrier!;
        public string FlightNumber => Offer.FlightNumbers.FirstOrDefault() ?? "—";
        public string Stops => Outbound?.Stops is int s ? (s == 0 ? "без пересадок" : $"{s}") : "—";
        public decimal Price => Offer.TotalPrice;
        public string Currency => Offer.Currency;
    }

    public sealed class FlightOfferDto
    {
        [JsonPropertyName("provider")] public string Provider { get; set; } = "";
        [JsonPropertyName("offer_id")] public string OfferId { get; set; } = "";
        [JsonPropertyName("carrier")] public string? Carrier { get; set; }
        [JsonPropertyName("flight_numbers")] public List<string> FlightNumbers { get; set; } = new();
        [JsonPropertyName("itineraries")] public List<FlightItineraryDto> Itineraries { get; set; } = new();
        [JsonPropertyName("currency")] public string Currency { get; set; } = "";

        [JsonPropertyName("total_price")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal TotalPrice { get; set; }
        [JsonPropertyName("price_per_passenger")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal? PricePerPassenger { get; set; }
        [JsonPropertyName("passenger_count")] public int PassengerCount { get; set; }
        [JsonPropertyName("expires_at")] public DateTimeOffset? ExpiresAt { get; set; }
        [JsonPropertyName("price_check_status")] public string PriceCheckStatus { get; set; } = "";
        [JsonPropertyName("price_is_estimate")] public bool PriceIsEstimate { get; set; }
        [JsonPropertyName("selection_token")] public string? SelectionToken { get; set; }

        [JsonIgnore]
        public string DisplayName
        {
            get
            {
                var route = string.Join(" / ", Itineraries.Select(itinerary =>
                    $"{itinerary.Origin ?? "?"}–{itinerary.Destination ?? "?"} " +
                    $"{itinerary.DepartureAt?.ToLocalTime().ToString("dd.MM HH:mm") ?? ""}" +
                    (itinerary.ArrivalAt is DateTimeOffset arrival
                        ? $"–{arrival.ToLocalTime():HH:mm}"
                        : "") +
                    FormatItineraryDetails(itinerary) +
                    FormatItineraryCarrier(itinerary)));
                var source = Provider == "travelpayouts" ? " · кэшированная цена" : "";
                var itineraryHasFlightDetails = Itineraries.Any(itinerary =>
                    !string.IsNullOrWhiteSpace(itinerary.Carrier)
                    || !string.IsNullOrWhiteSpace(itinerary.FlightNumber));
                var flights = FlightNumbers.Count == 0
                    ? ""
                    : $" · {string.Join(", ", FlightNumbers)}";
                var carrier = itineraryHasFlightDetails
                    ? ""
                    : $" · {Carrier ?? Provider}{flights}";
                return $"{route}{carrier} · {TotalPrice:0.00} {Currency}{source}";
            }
        }

        private static string FormatItineraryCarrier(FlightItineraryDto itinerary)
        {
            var values = new[] { itinerary.Carrier, itinerary.FlightNumber }
                .Where(value => !string.IsNullOrWhiteSpace(value));
            var details = string.Join(" ", values);
            return string.IsNullOrWhiteSpace(details) ? "" : $" · {details}";
        }

        private static string FormatItineraryDetails(FlightItineraryDto itinerary)
        {
            var details = new List<string>();
            if (itinerary.DurationMinutes is int duration)
                details.Add($"{duration / 60} ч {duration % 60:00} мин");
            if (itinerary.Stops is int stops)
                details.Add(stops == 0 ? "без пересадок" : $"{stops} перес.");
            return details.Count == 0 ? "" : $" ({string.Join(", ", details)})";
        }

        public override string ToString()
        {
            return DisplayName;
        }
    }

    public sealed class FlightItineraryDto
    {
        [JsonPropertyName("origin")] public string? Origin { get; set; }
        [JsonPropertyName("destination")] public string? Destination { get; set; }
        [JsonPropertyName("departure_date")] public DateOnly? DepartureDate { get; set; }
        [JsonPropertyName("duration_minutes")] public int? DurationMinutes { get; set; }
        [JsonPropertyName("stops")] public int? Stops { get; set; }
        [JsonPropertyName("departure_at")] public DateTimeOffset? DepartureAt { get; set; }
        [JsonPropertyName("arrival_at")] public DateTimeOffset? ArrivalAt { get; set; }
        [JsonPropertyName("segments")] public List<FlightSegmentDto> Segments { get; set; } = new();
        [JsonPropertyName("carrier")] public string? Carrier { get; set; }
        [JsonPropertyName("flight_number")] public string? FlightNumber { get; set; }
    }

    public sealed class FlightSegmentDto
    {
        [JsonPropertyName("origin")] public string? Origin { get; set; }
        [JsonPropertyName("destination")] public string? Destination { get; set; }
        [JsonPropertyName("departure_at")] public DateTimeOffset? DepartureAt { get; set; }
        [JsonPropertyName("arrival_at")] public DateTimeOffset? ArrivalAt { get; set; }
        [JsonPropertyName("carrier")] public string? Carrier { get; set; }
        [JsonPropertyName("flight_number")] public string? FlightNumber { get; set; }
    }

    public sealed class BookingCreateRequestDto
    {
        [JsonPropertyName("organizer_client_id")] public int OrganizerClientId { get; set; }
        [JsonPropertyName("tour_id")] public int TourId { get; set; }
        [JsonPropertyName("traveler_ids")] public List<int> TravelerIds { get; set; } = new();
        [JsonPropertyName("departure_date")] public DateOnly DepartureDate { get; set; }
        [JsonPropertyName("return_date")] public DateOnly ReturnDate { get; set; }
    }

    public sealed class BookingHotelRequestDto
    {
        [JsonPropertyName("hotel_id")] public int HotelId { get; set; }
        [JsonPropertyName("check_in")] public DateOnly CheckIn { get; set; }
        [JsonPropertyName("check_out")] public DateOnly CheckOut { get; set; }
        [JsonPropertyName("rooms")] public int Rooms { get; set; }
    }

    public sealed class BookingFlightRequestDto
    {
        [JsonPropertyName("selection_token")] public string SelectionToken { get; set; } = "";
        [JsonPropertyName("confirm_price_change")] public bool ConfirmPriceChange { get; set; }
        [JsonPropertyName("traveler_id")] public int TravelerId { get; set; }
        [JsonPropertyName("departure_at")] public DateTime DepartureAt { get; set; }
        [JsonPropertyName("arrival_at")] public DateTime ArrivalAt { get; set; }
    }

    public sealed class ManualFlightRequestDto
    {
        [JsonPropertyName("traveler_id")] public int TravelerId { get; set; }
        [JsonPropertyName("segments")] public List<ManualFlightSegmentDto> Segments { get; set; } = new();
        [JsonPropertyName("price")] public decimal Price { get; set; }
        [JsonPropertyName("currency")] public string Currency { get; set; } = "";
    }

    public sealed class ManualFlightSegmentDto
    {
        [JsonPropertyName("origin")] public string Origin { get; set; } = "";
        [JsonPropertyName("destination")] public string Destination { get; set; } = "";
        [JsonPropertyName("departure_at")] public DateTime DepartureAt { get; set; }
        [JsonPropertyName("arrival_at")] public DateTime ArrivalAt { get; set; }
        [JsonPropertyName("carrier")] public string Carrier { get; set; } = "";
        [JsonPropertyName("flight_number")] public string? FlightNumber { get; set; }
    }

    public sealed class ManualFlightSegmentInput
    {
        public string Origin { get; set; } = "";
        public string Destination { get; set; } = "";
        public string DepartureDate { get; set; } = "";
        public string DepartureTime { get; set; } = "";
        public string ArrivalDate { get; set; } = "";
        public string ArrivalTime { get; set; } = "";
        public string Carrier { get; set; } = "";
        public string FlightNumber { get; set; } = "";
    }

    public sealed class BookingStepRequestDto
    {
        [JsonPropertyName("current_step")] public string CurrentStep { get; set; } = "";
    }

    public sealed class BookingDto
    {
        [JsonPropertyName("id")] public int Id { get; set; }
        [JsonPropertyName("max_flights")] public int MaxFlights { get; set; } = 10;
        [JsonPropertyName("organizer_client_id")] public int OrganizerClientId { get; set; }
        [JsonPropertyName("tour_id")] public int TourId { get; set; }
        [JsonPropertyName("status")] public string Status { get; set; } = "";
        [JsonPropertyName("current_step")] public string CurrentStep { get; set; } = "";

        [JsonPropertyName("total_price")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal TotalPrice { get; set; }

        [JsonPropertyName("currency")] public string Currency { get; set; } = "";
        [JsonPropertyName("departure_date")] public DateOnly? DepartureDate { get; set; }
        [JsonPropertyName("return_date")] public DateOnly? ReturnDate { get; set; }
        [JsonPropertyName("created_at")] public DateTime CreatedAt { get; set; }
        [JsonPropertyName("updated_at")] public DateTime UpdatedAt { get; set; }
        [JsonPropertyName("suspended_at")] public DateTime? SuspendedAt { get; set; }
        [JsonPropertyName("suspension_reason")] public string? SuspensionReason { get; set; }
        [JsonPropertyName("suspended_from_status")] public string? SuspendedFromStatus { get; set; }
        [JsonPropertyName("resumed_at")] public DateTime? ResumedAt { get; set; }
        [JsonPropertyName("resume_count")] public int ResumeCount { get; set; }

        [JsonPropertyName("travelers")] public List<BookingTravelerDto> Travelers { get; set; } = new();
        [JsonPropertyName("items")] public List<BookingItemDto> Items { get; set; } = new();
        [JsonPropertyName("warnings")] public List<string> Warnings { get; set; } = new();
    }

    public sealed class BookingTravelerDto
    {
        [JsonPropertyName("id")] public int Id { get; set; }
        [JsonPropertyName("booking_id")] public int BookingId { get; set; }
        [JsonPropertyName("client_id")] public int ClientId { get; set; }
        [JsonPropertyName("added_at")] public DateTime AddedAt { get; set; }
    }

    public sealed class BookingItemDto
    {
        [JsonPropertyName("id")] public int Id { get; set; }
        [JsonPropertyName("traveler_id")] public int? TravelerId { get; set; }
        [JsonPropertyName("booking_id")] public int BookingId { get; set; }
        [JsonPropertyName("item_type")] public string ItemType { get; set; } = "";
        [JsonPropertyName("description")] public string Description { get; set; } = "";
        [JsonPropertyName("reference_id")] public int? ReferenceId { get; set; }
        [JsonPropertyName("quantity")] public int Quantity { get; set; }

        [JsonPropertyName("unit_price")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal UnitPrice { get; set; }

        [JsonPropertyName("line_total")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal LineTotal { get; set; }

        [JsonPropertyName("currency")] public string Currency { get; set; } = "";
        [JsonPropertyName("hotel_id")] public int? HotelId { get; set; }
        [JsonPropertyName("check_in")] public DateOnly? CheckIn { get; set; }
        [JsonPropertyName("check_out")] public DateOnly? CheckOut { get; set; }
        [JsonPropertyName("rooms")] public int? Rooms { get; set; }
        [JsonPropertyName("flight_snapshot")] public FlightOfferDto? FlightSnapshot { get; set; }
    }

    public sealed class PaymentCreateRequestDto
    {
        [JsonPropertyName("idempotency_key")] public string IdempotencyKey { get; set; } = "";
    }

    public sealed class TestPaymentResultRequestDto
    {
        [JsonPropertyName("event_id")] public string EventId { get; set; } = "";
        [JsonPropertyName("outcome")] public string Outcome { get; set; } = "";
        [JsonPropertyName("reason")] public string? Reason { get; set; }
    }

    public sealed class PaymentOperationDto
    {
        [JsonPropertyName("payment")] public PaymentDto Payment { get; set; } = new();
        [JsonPropertyName("booking_status")] public string BookingStatus { get; set; } = "";
        [JsonPropertyName("event_result")] public string EventResult { get; set; } = "";
        [JsonPropertyName("duplicate")] public bool Duplicate { get; set; }
    }

    public sealed class PaymentDto
    {
        [JsonPropertyName("id")] public int Id { get; set; }
        [JsonPropertyName("amount")]
        [JsonNumberHandling(JsonNumberHandling.AllowReadingFromString)]
        public decimal Amount { get; set; }
        [JsonPropertyName("currency")] public string Currency { get; set; } = "";
        [JsonPropertyName("status")] public string Status { get; set; } = "";
        [JsonPropertyName("is_test")] public bool IsTest { get; set; }
    }
}
