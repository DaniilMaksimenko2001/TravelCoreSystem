using System;
using System.Windows.Navigation;
using TravelCoreClient.Models;

namespace TravelCoreClient
{
    public static class BookingWorkflowNavigation
    {
        public static bool CanOpen(BookingDto? booking) =>
            booking?.Status is "draft" or "visa_pending" or "awaiting_payment" or "confirmed";

        public static string GetUnavailableReason(BookingDto? booking)
        {
            if (booking is null)
                return "Выберите бронирование в списке.";

            return booking.Status switch
            {
                "completed" => "Бронь уже завершена.",
                "cancelled" => "Бронь отменена.",
                "expired" => "Бронь истекла.",
                _ => $"Для статуса «{booking.Status}» открытие мастера недоступно."
            };
        }

        public static string GetOpenTooltip(BookingDto? booking)
        {
            if (booking is null)
                return "Выберите бронирование в списке.";
            if (!CanOpen(booking))
                return GetUnavailableReason(booking);
            if (booking.Status == "confirmed")
                return "Открыть документы, скачать файлы или завершить бронь.";
            return "Открыть мастер на сохранённом шаге.";
        }

        public static void Open(NavigationService? navigationService, BookingDto booking)
        {
            if (!CanOpen(booking))
                throw new InvalidOperationException(GetUnavailableReason(booking));
            if (navigationService is null)
                throw new InvalidOperationException("Навигация недоступна.");

            var page = booking.Status == "confirmed"
                ? new AddBookingPage(booking, readOnly: true, allowCompletion: true)
                : new AddBookingPage(booking);
            navigationService.Navigate(page);
        }
    }
}
