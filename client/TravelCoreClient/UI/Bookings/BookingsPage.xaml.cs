using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{

    public sealed class BookingRow
    {
        public int Id { get; init; }
        public string ClientName { get; init; } = "";
        public string Destination { get; init; } = "";
        public DateTime BookingDate { get; init; }
        public DateTime? StartDate { get; init; }
        public string Status { get; init; } = "";
        public string CurrentStep { get; init; } = "";

        public BookingDto Source { get; init; } = null!; // для Edit/Delete
    }

    public partial class BookingsPage : Page
    {

        private List<BookingRow> _allRows = new();

        public BookingsPage()
        {
            InitializeComponent();
        }

        // ---------- Загрузка ----------

        private async void Page_Loaded(object sender, RoutedEventArgs e)
        {
            await LoadBookingsAsync();
        }

        private async void Refresh_Click(object sender, RoutedEventArgs e)
        {
            await LoadBookingsAsync();
        }

        private async Task LoadBookingsAsync()
        {
            Progress.Visibility = Visibility.Visible;
            RefreshButton.IsEnabled = false;
            ErrorBanner.Visibility = Visibility.Collapsed;

            try
            {
                // три запроса параллельно
                var bookingsTask = BookingWizardService.GetAllBookings();
                var clientsTask = ClientsService.GetAllAsync();
                var toursTask = ToursService.GetAllAsync();
                await Task.WhenAll(bookingsTask, clientsTask, toursTask);

                List<BookingDto> bookings = bookingsTask.Result;

                var clientNames = clientsTask.Result
                    .ToDictionary(c => c.Id, c => c.FullName);

                // ToursService напрямую (не GetToursAsync): там нет фильтра по IsActive,
                // и бронирования на неактивные туры не потеряют направление
                var tours = toursTask.Result.ToDictionary(t => t.Id);

                // TODO: справочник стран. Пока пусто, и в "Направлении" будет название тура.
                // Когда появится CountriesService:
                // var countries = (await CountriesService.GetAllAsync())
                //     .ToDictionary(c => c.Id, c => c.Name);
                var countries = new Dictionary<int, string>();

                _allRows = bookings.Select(b =>
                {
                    tours.TryGetValue(b.TourId, out var tour);

                    string clientName = clientNames.TryGetValue(b.OrganizerClientId, out var cn)
                        ? cn
                        : $"Клиент #{b.OrganizerClientId}";

                    string destination = "—";
                    if (tour != null)
                        destination = countries.TryGetValue(tour.CountryId, out var country)
                            ? country
                            : tour.Name;

                    return new BookingRow
                    {
                        Id = b.Id,
                        ClientName = clientName,
                        Destination = destination,
                        BookingDate = b.CreatedAt,
                        StartDate = b.DepartureDate?.ToDateTime(TimeOnly.MinValue)
                                    ?? tour?.StartDate.ToDateTime(TimeOnly.MinValue),
                        Status = b.Status,
                        CurrentStep = b.CurrentStep,   
                        Source = b
                    };
                })
                .OrderByDescending(r => r.Id)
                .ToList();

                ApplyFilter();
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    ErrorText.Text = ApiErrors.Describe(ex);
                    ErrorBanner.Visibility = Visibility.Visible;
                }
            }
            finally
            {
                Progress.Visibility = Visibility.Collapsed;
                RefreshButton.IsEnabled = true;
            }
        }

        // ---------- Поиск и счётчики ----------

        private void ApplyFilter()
        {
            var q = SearchBox.Text.Trim();
            var filtered = string.IsNullOrEmpty(q)
                ? _allRows
                : _allRows.Where(r =>
                      r.ClientName.Contains(q, StringComparison.OrdinalIgnoreCase) ||
                      r.Destination.Contains(q, StringComparison.OrdinalIgnoreCase) ||
                      r.Status.Contains(q, StringComparison.OrdinalIgnoreCase)).ToList();

            BookingsGrid.ItemsSource = filtered;
            EmptyState.Visibility = filtered.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
            TotalCountText.Text = _allRows.Count.ToString();
            PendingCountText.Text = _allRows.Count(r =>
                string.Equals(r.Status, "pending", StringComparison.OrdinalIgnoreCase)).ToString();
            FilteredCountText.Text = filtered.Count.ToString();
        }

        private void SearchBox_TextChanged(object sender, TextChangedEventArgs e)
        {
            if (!IsLoaded) return;
            ApplyFilter();
        }

        // ---------- Таблица и кнопки ----------

        private void BookingsGrid_SelectionChanged(object sender, SelectionChangedEventArgs e)
        {
            bool hasSelection = BookingsGrid.SelectedItem is BookingRow;
            EditButton.IsEnabled = hasSelection;
            DeleteButton.IsEnabled = hasSelection;
        }

        private void BookingsGrid_DoubleClick(object sender, MouseButtonEventArgs e)
        {
            Edit_Click(sender, e);
        }

        private void Add_Click(object sender, RoutedEventArgs e)
        {
            NavigationService?.Navigate(new AddBookingPage());
        }

        private async void Edit_Click(object sender, RoutedEventArgs e)
        {
            if (BookingsGrid.SelectedItem is not BookingRow row) return;

            try
            {
                var booking = await BookingWizardService.GetBookingAsync(row.Id);

                // значения Status подставь свои, я их не видел
                if (booking.Status is "paid" or "cancelled")
                {
                    ErrorText.Text = "Это бронирование уже нельзя изменить.";
                    ErrorBanner.Visibility = Visibility.Visible;
                    return;
                }

                ErrorBanner.Visibility = Visibility.Collapsed;
                NavigationService?.Navigate(new AddBookingPage(booking));
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    ErrorText.Text = ApiErrors.Describe(ex);
                    ErrorBanner.Visibility = Visibility.Visible;
                }
            }
        }

        private void Delete_Click(object sender, RoutedEventArgs e)
        {
            if (BookingsGrid.SelectedItem is not BookingRow row) return;
            // row.Source: BookingDto выбранного бронирования
        }
    }
}