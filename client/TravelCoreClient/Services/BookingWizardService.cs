using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json;
using System.Collections.Generic;
using TravelCoreClient.Models;
using static System.Net.WebRequestMethods;

namespace TravelCoreClient.Services
{
    public static class BookingWizardService
    {
        public static async Task<List<BookingTourDto>> GetToursAsync()
        {
            var tours = await ToursService.GetAllAsync();

            return tours
                .Where(t => t.IsActive)
                .Select(t => new BookingTourDto
                {
                    Id = t.Id,
                    Name = t.Name,
                    CountryId = t.CountryId,
                    DurationDays = t.DurationDays,
                    BasePrice = t.BasePrice,
                    IsActive = t.IsActive,
                    Type = t.Type,
                    StartDate = t.StartDate.ToDateTime(TimeOnly.MinValue),
                    EndDate = t.EndDate.ToDateTime(TimeOnly.MinValue)
                })
                .ToList();
        }

        public static async Task<List<BookingHotelDto>> GetHotelsAsync(int countryId)
        {
            var page = await GetAsync<BookingHotelPageDto>(
                $"hotels?page=1&size=100&country_id={countryId}&is_active=true");
            return page.Items;
        }

        public static Task<BookingDto> CreateBookingAsync(BookingCreateRequestDto request) =>
            PostAsync<BookingCreateRequestDto, BookingDto>("bookings", request);

        public static Task<BookingDto> GetBookingAsync(int bookingId) =>
            GetAsync<BookingDto>($"bookings/{bookingId}");
        public static Task<List<PaymentDto>> GetBookingPaymentsAsync(int bookingId) =>
            GetAsync<List<PaymentDto>>($"bookings/{bookingId}/payments");
        public static Task<List<BookingDto>> GetAllBookings() => GetAsync<List<BookingDto>>("bookings");
        public static Task<List<BookingDto>> GetBookingsPageAsync(int offset, int limit) =>
            GetAsync<List<BookingDto>>($"bookings?offset={offset}&limit={limit}");
        public static Task<BookingDto> CancelBookingAsync(int bookingId) =>
            PostAsync<object, BookingDto>($"bookings/{bookingId}/cancel", new { });
        public static async Task<BookingDto> CompleteBookingAsync(int bookingId)
        {
            using var response = await ApiClient.Http.PostAsync(
                $"bookings/{bookingId}/complete", content: null);
            await ApiErrors.ThrowIfErrorAsync(response);
            return await ReadResponseAsync<BookingDto>(response);
        }

        public static Task<byte[]> GetHotelVoucherAsync(int bookingId, int itemId) =>
            GetBytesAsync($"bookings/{bookingId}/documents/hotel-vouchers/{itemId}");

        public static Task<byte[]> GetTravelerTicketsAsync(int bookingId, int travelerId) =>
            GetBytesAsync($"bookings/{bookingId}/documents/tickets/{travelerId}");

        public static Task<BookingDto> AddHotelAsync(
            int bookingId, BookingHotelRequestDto request) =>
            PostAsync<BookingHotelRequestDto, BookingDto>(
                $"bookings/{bookingId}/hotels", request);

        public static Task<BookingDto> AddManualFlightAsync(
            int bookingId, ManualFlightRequestDto request) =>
            PostAsync<ManualFlightRequestDto, BookingDto>(
                $"bookings/{bookingId}/flights/manual", request);

        public static Task<BookingDto> RemoveFlightAsync(int bookingId, int itemId) =>
            DeleteAsync<BookingDto>($"bookings/{bookingId}/flights/{itemId}");

        public static Task<BookingDto> SetBookingStepAsync(
            int bookingId, string step) =>
            PutAsync<BookingStepRequestDto, BookingDto>(
                $"bookings/{bookingId}",
                new BookingStepRequestDto { CurrentStep = step });

        public static Task<PaymentOperationDto> CreateTestPaymentAsync(
            int bookingId, string idempotencyKey) =>
            PostAsync<PaymentCreateRequestDto, PaymentOperationDto>(
                $"bookings/{bookingId}/payments",
                new PaymentCreateRequestDto { IdempotencyKey = idempotencyKey });

        public static Task<PaymentOperationDto> ProcessTestPaymentAsync(
            int paymentId, TestPaymentResultRequestDto request) =>
            PostAsync<TestPaymentResultRequestDto, PaymentOperationDto>(
                $"payments/{paymentId}/test-result", request);
        public static Task<BookingDto> AddTravelerAsync(int bookingId, int clientId) =>
    PostAsync<BookingTravelerRequestDto, BookingDto>(
        $"bookings/{bookingId}/travelers",
        new BookingTravelerRequestDto { ClientId = clientId });

        public static Task<BookingDto> RemoveTravelerAsync(int bookingId, int clientId) =>
            DeleteAsync<BookingDto>($"bookings/{bookingId}/travelers/{clientId}");

        public static Task<BookingDto> RemoveHotelAsync(int bookingId, int itemId) =>
            DeleteAsync<BookingDto>($"bookings/{bookingId}/hotels/{itemId}");

        private static async Task<T> DeleteAsync<T>(string url)
        {
            using var response = await ApiClient.Http.DeleteAsync(url);
            await ApiErrors.ThrowIfErrorAsync(response);
            return await ReadResponseAsync<T>(response);
        }
        private static async Task<T> GetAsync<T>(string url)
        {
            using var response = await ApiClient.Http.GetAsync(url);
            await ApiErrors.ThrowIfErrorAsync(response);
            return await ReadResponseAsync<T>(response);
        }

        private static async Task<byte[]> GetBytesAsync(string url)
        {
            using var response = await ApiClient.Http.GetAsync(url);
            await ApiErrors.ThrowIfErrorAsync(response);
            return await response.Content.ReadAsByteArrayAsync();
        }

        private static async Task<TResponse> PostAsync<TRequest, TResponse>(
            string url, TRequest request)
        {
            using var response = await ApiClient.Http.PostAsJsonAsync(url, request);
            await ApiErrors.ThrowIfErrorAsync(response);
            return await ReadResponseAsync<TResponse>(response);
        }

        private static async Task<TResponse> PutAsync<TRequest, TResponse>(
            string url, TRequest request)
        {
            using var response = await ApiClient.Http.PutAsJsonAsync(url, request);
            await ApiErrors.ThrowIfErrorAsync(response);
            return await ReadResponseAsync<TResponse>(response);
        }

        private static async Task<T> ReadResponseAsync<T>(HttpResponseMessage response)
        {
            return await response.Content.ReadFromJsonAsync<T>()
                ?? throw new JsonException("The server returned an empty response.");
        }
    }
}
