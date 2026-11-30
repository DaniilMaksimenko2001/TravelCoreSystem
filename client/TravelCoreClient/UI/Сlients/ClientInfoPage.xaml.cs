using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class ClientInfoPage : Page
    {
        private const int BookingPageSize = 100;
        private readonly int _clientId;
        private List<BookingRow> _bookings = new();
        private Dictionary<int, TourDto> _toursById = new();
        private bool _busy;

        public ClientInfoPage(int clientId)
        {
            InitializeComponent();
            _clientId = clientId;
        }

        private async void Page_Loaded(object sender, RoutedEventArgs e) =>
            await LoadDataAsync();

        private async void RefreshSelected_Click(object sender, RoutedEventArgs e)
        {
            if (InProgressGrid.SelectedItem is BookingRow)
                await LoadDataAsync();
        }

        private async Task LoadDataAsync()
        {
            SetBusy(true);
            ErrorBanner.Visibility = Visibility.Collapsed;

            try
            {
                if (_clientId <= 0)
                    throw new InvalidOperationException("Не удалось определить ID клиента.");

                var clientTask = ClientsService.GetByIdAsync(_clientId);
                var bookingsTask = GetAllBookingsAsync();
                var toursTask = ToursService.GetAllAsync();
                await Task.WhenAll(clientTask, bookingsTask, toursTask);

                var client = await clientTask;
                var bookings = await bookingsTask;
                _toursById = (await toursTask).ToDictionary(tour => tour.Id);

                ClientTitleText.Text = $"{client.Surname} {client.Name}".Trim();
                ClientIdText.Text = client.Id.ToString();
                SurnameText.Text = client.Surname;
                NameText.Text = client.Name;
                EmailText.Text = DisplayValue(client.Email);
                PhoneText.Text = DisplayValue(client.Phone);
                PassportText.Text = DisplayValue(client.Passport);
                CreatedAtText.Text = client.CreatedAt?.ToString("dd.MM.yyyy") ?? "—";

                _bookings = bookings
                    .Where(booking =>
                        booking.OrganizerClientId == _clientId ||
                        booking.Travelers.Any(traveler => traveler.ClientId == _clientId))
                    .OrderByDescending(booking => booking.CreatedAt)
                    .ThenByDescending(booking => booking.Id)
                    .Select(CreateRow)
                    .ToList();

                var cancelledCount = _bookings.Count(row => row.Status == "cancelled");
                var completedCount = _bookings.Count(
                    row => row.IsCompleted && row.Status != "cancelled");
                TotalBookingsText.Text = _bookings.Count.ToString();
                InProgressBookingsText.Text =
                    (_bookings.Count - completedCount - cancelledCount).ToString();
                CompletedBookingsText.Text = completedCount.ToString();
                CancelledBookingsText.Text = cancelledCount.ToString();

                ApplyBookingSections();
                StatusText.Text = $"Загружено бронирований: {_bookings.Count}";
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    var message = ApiErrors.Describe(ex);
                    ErrorText.Text = message;
                    ErrorBanner.Visibility = Visibility.Visible;
                    StatusText.Text = $"Не удалось загрузить информацию о клиенте: {message}";
                }
            }
            finally
            {
                SetBusy(false);
            }
        }

        private BookingRow CreateRow(BookingDto booking)
        {
            _toursById.TryGetValue(booking.TourId, out var tour);
            return new BookingRow
            {
                Booking = booking,
                Destination = tour?.Name ?? "—",
                StartDate = booking.DepartureDate?.ToDateTime(TimeOnly.MinValue)
                    ?? (tour == null
                        ? null
                        : tour.StartDate.ToDateTime(TimeOnly.MinValue))
            };
        }

        private static async Task<List<BookingDto>> GetAllBookingsAsync()
        {
            var bookings = new List<BookingDto>();
            var offset = 0;
            List<BookingDto> page;
            do
            {
                page = await BookingWizardService.GetBookingsPageAsync(
                    offset, BookingPageSize);
                bookings.AddRange(page);
                offset += page.Count;
            }
            while (page.Count == BookingPageSize);

            return bookings;
        }

        private void ApplyBookingSections()
        {
            var inProgress = _bookings.Where(row => !row.IsCompleted).ToList();
            var completed = _bookings.Where(row => row.IsCompleted).ToList();

            InProgressGrid.ItemsSource = inProgress;
            InProgressGrid.Visibility = inProgress.Count == 0
                ? Visibility.Collapsed
                : Visibility.Visible;
            InProgressEmptyText.Visibility = _bookings.Count > 0 && inProgress.Count == 0
                ? Visibility.Visible
                : Visibility.Collapsed;

            CompletedGrid.ItemsSource = completed;
            CompletedGrid.Visibility = completed.Count == 0
                ? Visibility.Collapsed
                : Visibility.Visible;
            CompletedEmptyText.Visibility = _bookings.Count > 0 && completed.Count == 0
                ? Visibility.Visible
                : Visibility.Collapsed;
            EmptyBookingsText.Visibility = _bookings.Count == 0
                ? Visibility.Visible
                : Visibility.Collapsed;

            ClearSelections();
        }

        private void SetBusy(bool busy)
        {
            _busy = busy;
            LoadingText.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
            UpdateActionButtons();
        }

        private void InProgressGrid_SelectionChanged(object sender, SelectionChangedEventArgs e)
        {
            if (InProgressGrid.SelectedItem != null)
                CompletedGrid.SelectedItem = null;
            UpdateActionButtons();
        }

        private void CompletedGrid_SelectionChanged(object sender, SelectionChangedEventArgs e)
        {
            if (CompletedGrid.SelectedItem != null)
                InProgressGrid.SelectedItem = null;
            UpdateActionButtons();
        }

        private void ClearSelections()
        {
            InProgressGrid.SelectedItem = null;
            CompletedGrid.SelectedItem = null;
            UpdateActionButtons();
        }

        private void UpdateActionButtons()
        {
            var inProgress = InProgressGrid.SelectedItem as BookingRow;
            var completed = CompletedGrid.SelectedItem as BookingRow;
            InProgressEditButton.IsEnabled = !_busy && inProgress?.CanEdit == true;
            InProgressRefreshButton.IsEnabled = !_busy && inProgress != null;
            CompletedViewButton.IsEnabled = !_busy && completed?.CanViewResult == true;
            CompletedCancelButton.IsEnabled = !_busy && completed?.CanCancel == true;
        }

        private async void EditSelected_Click(object sender, RoutedEventArgs e) =>
            await OpenSelectedForEditAsync();

        private async void InProgressGrid_DoubleClick(
            object sender, System.Windows.Input.MouseButtonEventArgs e) =>
            await OpenSelectedForEditAsync();

        private async Task OpenSelectedForEditAsync()
        {
            if (InProgressGrid.SelectedItem is not BookingRow row || !row.CanEdit)
                return;

            try
            {
                var booking = await BookingWizardService.GetBookingAsync(row.Id);
                if (booking.Status != "draft")
                {
                    ShowError("Изменять можно только бронирования в статусе draft.");
                    await LoadDataAsync();
                    return;
                }

                NavigationService?.Navigate(new AddBookingPage(booking));
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
        }

        private async void ViewResult_Click(object sender, RoutedEventArgs e) =>
            await ViewSelectedResultAsync();

        private async void CompletedGrid_DoubleClick(
            object sender, System.Windows.Input.MouseButtonEventArgs e) =>
            await ViewSelectedResultAsync();

        private async Task ViewSelectedResultAsync()
        {
            if (CompletedGrid.SelectedItem is not BookingRow row || !row.CanViewResult)
                return;

            try
            {
                var booking = await BookingWizardService.GetBookingAsync(row.Id);
                if (booking.Status != "cancelled" &&
                    (booking.Status != "confirmed" || booking.CurrentStep != "documents"))
                {
                    ShowError("Результат доступен только на финальном шаге бронирования.");
                    await LoadDataAsync();
                    return;
                }

                NavigationService?.Navigate(new AddBookingPage(booking, readOnly: true));
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
        }

        private async void CancelSelected_Click(object sender, RoutedEventArgs e)
        {
            if (CompletedGrid.SelectedItem is not BookingRow row || !row.CanCancel)
                return;

            var answer = MessageBox.Show(
                $"Отменить бронирование №{row.Id}?",
                "Подтверждение отмены",
                MessageBoxButton.YesNo,
                MessageBoxImage.Question);
            if (answer != MessageBoxResult.Yes)
                return;

            CompletedCancelButton.IsEnabled = false;
            try
            {
                await BookingWizardService.CancelBookingAsync(row.Id);
                await LoadDataAsync();
            }
            catch (Exception ex)
            {
                ShowError(ex);
            }
            finally
            {
                UpdateActionButtons();
            }
        }

        private void Back_Click(object sender, RoutedEventArgs e)
        {
            if (NavigationService?.CanGoBack == true)
                NavigationService.GoBack();
            else
                NavigationService?.Navigate(new ClientsPage());
        }

        private void ShowError(Exception ex)
        {
            if (ApiErrors.IsUnauthorized(ex))
                return;

            ShowError(ApiErrors.Describe(ex));
        }

        private void ShowError(string message)
        {
            ErrorText.Text = message;
            ErrorBanner.Visibility = Visibility.Visible;
            StatusText.Text = message;
        }

        private static string DisplayValue(string? value) =>
            string.IsNullOrWhiteSpace(value) ? "—" : value;
    }
}
